import os
from pathlib import Path
from typing import Annotated

from dotenv import load_dotenv
from fastapi import Depends
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")
url = os.getenv("DATABASE_URL") or f"sqlite:///{(ROOT / 'inkgrade.db').as_posix()}"
if url.startswith("postgresql://"):
    url = url.replace("postgresql://", "postgresql+psycopg://", 1)


def make_engine(dsn):
    engine = create_engine(dsn, pool_pre_ping=True)
    if engine.dialect.name == "sqlite":
        @event.listens_for(engine, "connect")
        def sqlite_setup(connection, _):
            connection.execute("PRAGMA foreign_keys=ON")
            connection.execute("PRAGMA busy_timeout=10000")
    return engine


engine = make_engine(url)
Sessions = sessionmaker(engine, expire_on_commit=False)


def get_db():
    with Sessions() as db:
        yield db


Db = Annotated[Session, Depends(get_db)]
