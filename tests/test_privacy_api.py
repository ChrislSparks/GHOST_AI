import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.db.database import Base, get_db
from backend.db.models import Conversation
from backend.main import app


@pytest.fixture
def privacy_client():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    Base.metadata.create_all(bind=engine)
    TestSession = sessionmaker(bind=engine)

    def override_get_db():
        db = TestSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db

    try:
        yield TestClient(app), TestSession
    finally:
        app.dependency_overrides.pop(get_db, None)
        engine.dispose()


def test_deletion_requires_confirmation(privacy_client):
    client, TestSession = privacy_client

    with TestSession() as db:
        db.add(Conversation(title="Private chat"))
        db.commit()

    response = client.request(
        "DELETE",
        "/privacy/data",
        json={"confirm": False},
    )

    assert response.status_code == 400

    with TestSession() as db:
        assert len(db.scalars(select(Conversation)).all()) == 1


def test_confirmed_data_deletion(privacy_client):
    client, TestSession = privacy_client

    with TestSession() as db:
        db.add(Conversation(title="Private chat"))
        db.commit()

    response = client.request(
        "DELETE",
        "/privacy/data",
        json={"confirm": True},
    )

    assert response.status_code == 200
    assert response.json()["success"] is True

    with TestSession() as db:
        assert len(db.scalars(select(Conversation)).all()) == 0