from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from pydantic import BaseModel

from backend.db.database import get_db
from backend.privacy.data_deletion import DataDeletion


router = APIRouter(prefix="/privacy", tags=["Privacy"])


class DeleteDataRequest(BaseModel):
    confirm: bool = False


@router.delete("/data")
def delete_user_data(
    body: DeleteDataRequest,
    db: Session = Depends(get_db)
):
    if not body.confirm:
        raise HTTPException(
            status_code=400,
            detail="Deletion requires confirmation."
        )

    deletion = DataDeletion()

    if not deletion.delete_user_data(db):
        raise HTTPException(
            status_code=500,
            detail="Unable to delete user data."
        )

    return {
        "success": True,
        "message": "Stored user data deleted successfully."
    }