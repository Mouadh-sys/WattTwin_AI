from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from fastapi import Request
from sqlalchemy import create_engine, inspect
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.models import Base


def make_engine(url: str) -> Engine:
    if url.startswith("sqlite"):
        kwargs: dict[str, object] = {"connect_args": {"check_same_thread": False, "timeout": 30}}
        if ":memory:" in url or url.endswith("://"):
            kwargs["poolclass"] = StaticPool
        return create_engine(url, **kwargs)
    return create_engine(url, pool_pre_ping=True)


def make_session_factory(url: str) -> sessionmaker[Session]:
    return sessionmaker(make_engine(url), expire_on_commit=False)


def init_db(factory: sessionmaker[Session]) -> None:
    engine = factory.kw["bind"]
    assert isinstance(engine, Engine)
    config = Config(str(Path(__file__).resolve().parents[2] / "alembic.ini"))
    with engine.begin() as connection:
        tables = set(inspect(connection).get_table_names())
        model_tables = set(Base.metadata.tables)
        existing_model_tables = tables & model_tables
        if existing_model_tables and "alembic_version" not in tables:
            if not model_tables <= tables:
                raise RuntimeError("Existing database has an incomplete schema; review and migrate it manually")
            if compare_metadata(MigrationContext.configure(connection), Base.metadata):
                raise RuntimeError("Existing database schema differs from the Alembic baseline; review it manually")
            config.attributes["connection"] = connection
            command.stamp(config, "head")
        config.attributes["connection"] = connection
        command.upgrade(config, "head")


def get_db(request: Request) -> Iterator[Session]:
    with request.app.state.session_factory() as session:
        yield session
