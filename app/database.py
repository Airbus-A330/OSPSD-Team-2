"""Database selection and short transactions shared by the durable MS2 stores.

Queries use numbered bind parameters ($1, $2, ...) supported by both SQLite
and psycopg's RawCursor. Values are always bound by the driver.
"""

from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass, field
from enum import IntEnum
import os
from pathlib import Path
import sqlite3
from typing import Any
from threading import Lock as Mutex

import psycopg
from psycopg.rows import dict_row


type Connection = sqlite3.Connection | psycopg.Connection[Any]


@dataclass(frozen=True)
class Postgres:
    url: str = field(repr=False)

    _pending: list[Callable[[Connection], None]] = field(
        default_factory=list, init=False, compare=False, repr=False
    )
    _mutex: Mutex = field(default_factory=Mutex, init=False, compare=False, repr=False)

    def register(self, initializer: Callable[[Connection], None]) -> None:
        with self._mutex:
            self._pending.append(initializer)

    def initialize(self, db: psycopg.Connection[Any]) -> None:
        # Delay DDL until the first probe/request. The process can serve 503
        # through a cold database start, then recover without a restart.
        with self._mutex:
            if not self._pending:
                return
            with db.transaction():
                db.execute(
                    "SELECT pg_advisory_xact_lock($1::bigint)", (int(Lock.SCHEMA),)
                )
                for initialize in self._pending:
                    initialize(db)
            self._pending.clear()

    def __post_init__(self) -> None:
        if not self.url.startswith(("postgres://", "postgresql://")):
            raise ValueError("DATABASE_URL must be a PostgreSQL URL")


type Target = Postgres | Path

DATABASE_ERRORS = (sqlite3.Error, psycopg.Error)


class SQLiteConnection(sqlite3.Connection):
    """Bind SQLite's numbered names using the mapping expected by sqlite3."""

    def execute(self, sql: str, parameters: Any = (), /) -> sqlite3.Cursor:
        if isinstance(parameters, tuple):
            parameters = {str(i): value for i, value in enumerate(parameters, start=1)}
        return super().execute(sql, parameters)


class Lock(IntEnum):
    """Transaction-scoped advisory keys shared by API and agent processes."""

    SCHEMA = 922300
    APPROVAL = 922301
    PROVIDER = 922302
    RUN = 922303


def production_database() -> Postgres | None:
    if "DATABASE_URL" in os.environ:
        return Postgres(os.environ["DATABASE_URL"])
    return None


def configured_database(sqlite_setting: str, shared: Postgres | None) -> Target | None:
    if shared is not None:
        return shared
    path = os.getenv(sqlite_setting)
    return Path(path) if path else None


def add_timestamp_column(connection: Connection, table: str, column: str) -> None:
    """Add a nullable epoch-seconds column once; call under the schema lock.

    ``table`` and ``column`` are code constants, never user input.
    """
    if not isinstance(connection, sqlite3.Connection):
        # PostgreSQL REAL is single precision; epoch seconds need DOUBLE.
        connection.execute(
            f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {column} DOUBLE PRECISION"
        )
        return
    columns = {row[1] for row in connection.execute(f"PRAGMA table_info({table})")}
    if column not in columns:
        connection.execute(f"ALTER TABLE {table} ADD COLUMN {column} REAL")


def initialize_schema(
    target: Target, initializer: Callable[[Connection], None]
) -> None:
    if isinstance(target, Postgres):
        target.register(initializer)
    else:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.touch(mode=0o600, exist_ok=True)
        target.chmod(0o600)
        with transaction(target, lock=Lock.SCHEMA) as db:
            initializer(db)


@contextmanager
def transaction(
    target: Target, *, lock: Lock | None = None, named: bool = False
) -> Iterator[Connection]:
    """Commit on success, roll back on failure and close on both backends.

    Serialize schema constructors and short multi-statement writes across
    processes. Locks are released at transaction end, before provider calls.
    """
    if isinstance(target, Postgres):
        with psycopg.connect(target.url, connect_timeout=5) as pg:
            pg.cursor_factory = psycopg.RawCursor
            target.initialize(pg)
            if named:
                pg.row_factory = dict_row  # type: ignore[assignment]
            if lock is not None:
                pg.execute("SELECT pg_advisory_xact_lock($1::bigint)", (int(lock),))
            yield pg
    else:
        with (
            closing(sqlite3.connect(target, timeout=5, factory=SQLiteConnection)) as db,
            db,
        ):
            if named:
                db.row_factory = sqlite3.Row
            db.execute("BEGIN IMMEDIATE" if lock is not None else "BEGIN")
            yield db
