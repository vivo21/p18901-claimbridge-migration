from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Connection

from .config import DB_PATH
from .models import Base

DB_PATH.parent.mkdir(parents=True, exist_ok=True)
ENGINE = create_engine(
    "sqlite+pysqlite:///" + DB_PATH.as_posix(),
    connect_args={"check_same_thread": False, "timeout": 30, "isolation_level": None},
    pool_pre_ping=True,
    future=True,
)


@event.listens_for(ENGINE, "connect")
def _set_sqlite_pragmas(dbapi_connection, _connection_record) -> None:
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.execute("PRAGMA busy_timeout=30000")
    cursor.execute("PRAGMA synchronous=NORMAL")
    cursor.close()


def init_db() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with ENGINE.connect() as connection:
        connection.exec_driver_sql("PRAGMA journal_mode=WAL")
    Base.metadata.create_all(ENGINE)


@contextmanager
def write_transaction() -> Iterator[Connection]:
    """Open a serialized SQLite write transaction that spans every rule and write."""
    with ENGINE.connect() as connection:
        connection.exec_driver_sql("BEGIN IMMEDIATE")
        try:
            yield connection
            connection.commit()
        except BaseException:
            connection.rollback()
            raise
