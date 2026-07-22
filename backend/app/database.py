from __future__ import annotations

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import DATABASE_URL, ensure_data_directories


ensure_data_directories()
connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(DATABASE_URL, connect_args=connect_args)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    from . import models  # noqa: F401

    Base.metadata.create_all(bind=engine)
    if DATABASE_URL.startswith("sqlite"):
        inspector = inspect(engine)
        project_columns = {column["name"] for column in inspector.get_columns("projects")}
        if "source_url" not in project_columns:
            with engine.begin() as connection:
                connection.execute(text("ALTER TABLE projects ADD COLUMN source_url TEXT"))
        if "voiceover_generation_jobs" in inspector.get_table_names():
            job_columns = {column["name"] for column in inspector.get_columns("voiceover_generation_jobs")}
            if "progress_json" not in job_columns:
                with engine.begin() as connection:
                    connection.execute(text("ALTER TABLE voiceover_generation_jobs ADD COLUMN progress_json TEXT NOT NULL DEFAULT '{}'"))