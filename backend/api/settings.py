# G.H.O.S.T. - Settings API
# GET  /settings          : current settings
# PUT  /settings          : change any settings (send only the fields you want to change)
# GET  /settings/options  : the choices for each setting (for the settings page)

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from backend.core.personality import LENGTHS, MAX_RATE, MIN_RATE, STYLES, VOICES
from backend.db.crud import DatabaseService
from backend.db.database import get_db

router = APIRouter(prefix="/settings", tags=["settings"])


class SettingsOut(BaseModel):
    display_name: str
    voice_name: str | None
    speaking_rate: float
    response_style: str
    response_length: str


class SettingsIn(BaseModel):
    display_name: str | None = Field(None, max_length=100)
    voice_name: str | None = None
    speaking_rate: float | None = Field(None, ge=MIN_RATE, le=MAX_RATE)
    response_style: str | None = None
    response_length: str | None = None

    @field_validator("display_name")
    @classmethod
    def clean_name(cls, value):
        if value is None:
            return value
        value = value.strip()
        if not value:
            raise ValueError("Display name cannot be empty")
        return value

    @field_validator("voice_name")
    @classmethod
    def known_voice(cls, value):
        if value is not None and value not in VOICES:
            raise ValueError(f"Unknown voice: {value}")
        return value

    @field_validator("response_style")
    @classmethod
    def known_style(cls, value):
        if value is not None and value not in STYLES:
            raise ValueError(f"Unknown response style: {value}")
        return value

    @field_validator("response_length")
    @classmethod
    def known_length(cls, value):
        if value is not None and value not in LENGTHS:
            raise ValueError(f"Unknown response length: {value}")
        return value


def to_out(settings) -> SettingsOut:
    return SettingsOut(
        display_name=settings.display_name,
        voice_name=settings.voice_name,
        speaking_rate=settings.speaking_rate,
        response_style=settings.response_style,
        response_length=settings.response_length,
    )


@router.get("", response_model=SettingsOut)
def get_settings(db: Session = Depends(get_db)):
    return to_out(DatabaseService(db).get_settings())


@router.put("", response_model=SettingsOut)
def update_settings(body: SettingsIn, db: Session = Depends(get_db)):
    changes = body.model_dump(exclude_unset=True)
    # voice_name may be set to null on purpose (= default voice); other fields may not
    changes = {k: v for k, v in changes.items() if v is not None or k == "voice_name"}
    if not changes:
        raise HTTPException(status_code=400, detail="No settings to update")
    return to_out(DatabaseService(db).update_settings(**changes))


@router.get("/options")
def get_options():
    return {
        "voices": [{"id": name, "label": name, "description": desc} for name, desc in VOICES.items()],
        "styles": [{"id": key, "label": label, "description": desc} for key, (label, desc) in STYLES.items()],
        "lengths": [{"id": key, "label": label, "description": desc} for key, (label, desc) in LENGTHS.items()],
        "speaking_rate": {"min": MIN_RATE, "max": MAX_RATE, "default": 1.0},
    }
