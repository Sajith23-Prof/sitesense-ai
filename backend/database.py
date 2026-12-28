"""Database connection.

engine  = the connection to the SQLite file
session = one "conversation" with the database (read/write, then close)
"""
import os

from sqlmodel import Session, SQLModel, create_engine, select

from backend import models  # noqa: F401  (importing registers all tables)

os.makedirs("data", exist_ok=True)              # the server starts without this folder
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///data/sitesense.db")

# check_same_thread=False lets FastAPI use SQLite from different threads
engine = create_engine(DATABASE_URL, echo=False, connect_args={"check_same_thread": False})


def create_db() -> None:
    """Create all tables (only creates them if they don't exist yet)."""
    SQLModel.metadata.create_all(engine)


def is_empty() -> bool:
    """True when there is no project yet (e.g. a fresh server)."""
    with Session(engine) as session:
        return session.exec(select(models.Project)).first() is None


def get_session():
    """Give one database session to an API request, then close it automatically."""
    with Session(engine) as session:
        yield session