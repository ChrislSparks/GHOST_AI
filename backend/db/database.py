# Database connection and setup

import os

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker, DeclarativeBase

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./ghost.db")

connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}

engine = create_engine(DATABASE_URL, connect_args=connect_args)
SessionLocal = sessionmaker(bind=engine, autoflush=False)

class Base(DeclarativeBase):
    pass

# Gives each request its own session (FastAPI)
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

# Creates all tables for the database
def init_db():
    from backend.db import models
    Base.metadata.create_all(bind=engine)
    #Add new reminder columns to existing database
    #THis prevents errors if database was created before recurring reminders added.
    if DATABASE_URL.startswith("sqlite"):
        columns = { column["name"] 
                for column in inspect(engine).get_columns("reminders") 
                }
        additions = { "recurrence": "VARCHAR(20) NOT NULL DEFAULT 'once'",
                      "alert_ready": "BOOLEAN NOT NULL DEFAULT 0" 
                      }
        with engine.begin() as connection:
            for name, definition in additions.items():
                if name not in columns:
                    connection.execute(text(f"ALTER TABLE REMINDERS " f"ADD COLUMN {name} {definition}"))