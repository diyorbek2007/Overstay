"""SQLite persistence (standard library only).

Evidence, evaluations and analyst reviews are append-only: database triggers
refuse updates and deletes. A changed case is a new evidence version, and a
changed judgment is a new review revision.

Migrations are ordered lists of statements. ``PRAGMA user_version`` records how
many have been applied.
"""

import contextlib
import os
import sqlite3
import tempfile
from collections.abc import Iterator
from pathlib import Path

#: Marks a file as an Overstay database ("OVST").
APPLICATION_ID = 0x4F565354


def _append_only(table: str) -> list[str]:
    return [
        f"CREATE TRIGGER {table}_no_{verb} BEFORE {verb.upper()} ON {table} "
        f"BEGIN SELECT RAISE(ABORT, '{table} rows are immutable'); END"
        for verb in ("update", "delete")
    ]


MIGRATIONS: list[list[str]] = [
    # 1: cases, immutable evidence versions and evaluations.
    [
        """CREATE TABLE cases (
             case_id TEXT PRIMARY KEY,
             created_at TEXT NOT NULL)""",
        """CREATE TABLE evidence_versions (
             id INTEGER PRIMARY KEY,
             case_id TEXT NOT NULL REFERENCES cases(case_id),
             version INTEGER NOT NULL,
             sha256 TEXT NOT NULL,
             document TEXT NOT NULL,
             imported_at TEXT NOT NULL,
             UNIQUE (case_id, version),
             UNIQUE (case_id, sha256))""",
        """CREATE TABLE evaluations (
             id INTEGER PRIMARY KEY,
             evidence_id INTEGER NOT NULL REFERENCES evidence_versions(id),
             as_of TEXT NOT NULL,
             policy_version TEXT NOT NULL,
             recommendation TEXT NOT NULL,
             reason_code TEXT NOT NULL,
             controlling_ref TEXT,
             decision TEXT NOT NULL,
             created_at TEXT NOT NULL,
             UNIQUE (evidence_id, as_of, policy_version))""",
        """CREATE TABLE evaluation_refs (
             evaluation_id INTEGER NOT NULL REFERENCES evaluations(id),
             position INTEGER NOT NULL,
             ref TEXT NOT NULL,
             PRIMARY KEY (evaluation_id, position))""",
        *_append_only("evidence_versions"),
        *_append_only("evaluations"),
        *_append_only("evaluation_refs"),
    ],
    # 2: analyst reviews, kept apart from program recommendations.
    [
        """CREATE TABLE reviews (
             id INTEGER PRIMARY KEY,
             case_id TEXT NOT NULL REFERENCES cases(case_id),
             revision INTEGER NOT NULL,
             evidence_id INTEGER NOT NULL REFERENCES evidence_versions(id),
             as_of TEXT NOT NULL,
             action TEXT NOT NULL CHECK (action IN ('CLOSE','WATCH','VERIFY','ESCALATE')),
             rationale TEXT NOT NULL,
             next_action TEXT NOT NULL,
             after_reveal INTEGER NOT NULL CHECK (after_reveal IN (0, 1)),
             request_id TEXT NOT NULL UNIQUE,
             created_at TEXT NOT NULL,
             UNIQUE (case_id, revision))""",
        """CREATE TABLE review_refs (
             review_id INTEGER NOT NULL REFERENCES reviews(id),
             position INTEGER NOT NULL,
             ref TEXT NOT NULL,
             PRIMARY KEY (review_id, position))""",
        *_append_only("reviews"),
        *_append_only("review_refs"),
    ],
    # 3: more than one kind of case. Older programs refuse the file instead of failing on
    #    a case they cannot read.
    [
        "ALTER TABLE cases ADD COLUMN case_type TEXT NOT NULL DEFAULT 'admin_grant'",
        """CREATE TRIGGER cases_type_is_fixed BEFORE UPDATE OF case_type ON cases
           BEGIN SELECT RAISE(ABORT, 'the kind of a case cannot change'); END""",
    ],
    # 4: which source files an imported evidence version was read from. Older programs refuse
    #    the file, because they do not know the fields of an imported case.
    [
        """CREATE TABLE source_files (
             evidence_id INTEGER NOT NULL REFERENCES evidence_versions(id),
             position INTEGER NOT NULL,
             ref TEXT NOT NULL,
             name TEXT NOT NULL,
             sha256 TEXT NOT NULL,
             PRIMARY KEY (evidence_id, position))""",
        "CREATE INDEX source_files_by_hash ON source_files (sha256)",
        *_append_only("source_files"),
    ],
]


class StorageError(Exception):
    """The database file cannot be used safely."""


def _open(path: Path) -> sqlite3.Connection:
    # One connection serves one request, but the web layer may hand it between
    # worker threads, never to two at once.
    connection = sqlite3.connect(path, timeout=5, isolation_level=None, check_same_thread=False)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


@contextlib.contextmanager
def transaction(connection: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """All statements succeed together or none of them are kept."""
    connection.execute("BEGIN IMMEDIATE")
    try:
        yield connection
    except BaseException:
        connection.execute("ROLLBACK")
        raise
    else:
        connection.execute("COMMIT")


def _pragma(connection: sqlite3.Connection, name: str) -> int:
    return connection.execute(f"PRAGMA {name}").fetchone()[0]


def _check_ownership(connection: sqlite3.Connection) -> None:
    owner = _pragma(connection, "application_id")
    empty = connection.execute("SELECT count(*) FROM sqlite_master").fetchone()[0] == 0
    if owner != APPLICATION_ID and not (owner == 0 and empty):
        raise StorageError("this file is not an Overstay database")
    if _pragma(connection, "user_version") > len(MIGRATIONS):
        raise StorageError("this database was written by a newer version of Overstay")


def migrate(connection: sqlite3.Connection, target: int | None = None) -> None:
    target = len(MIGRATIONS) if target is None else target
    while True:
        with transaction(connection):
            # Re-read inside the write lock so two processes cannot apply a step twice.
            version = _pragma(connection, "user_version")
            if version >= target:
                return
            for statement in MIGRATIONS[version]:
                connection.execute(statement)
            connection.execute(f"PRAGMA application_id = {APPLICATION_ID}")
            connection.execute(f"PRAGMA user_version = {version + 1}")


def initialize(path: str | Path) -> None:
    """Create the database, or upgrade an older one."""
    path = Path(path)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with contextlib.closing(_open(path)) as connection:
            _check_ownership(connection)
            migrate(connection)
    except (OSError, sqlite3.DatabaseError):
        raise StorageError("the database could not be opened or upgraded") from None


@contextlib.contextmanager
def connect(path: str | Path) -> Iterator[sqlite3.Connection]:
    """A short-lived connection to an initialized database."""
    path = Path(path)
    if not path.is_file():
        raise StorageError("the database does not exist")
    with contextlib.closing(_open(path)) as connection:
        yield connection


def _validate_source(path: Path, *, newer_is_fine: bool = False) -> None:
    if not path.is_file():
        raise StorageError("the source file does not exist")
    try:
        with contextlib.closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)) as c:
            if _pragma(c, "application_id") != APPLICATION_ID:
                raise StorageError("the source is not an Overstay database")
            if _pragma(c, "user_version") > len(MIGRATIONS) and not newer_is_fine:
                raise StorageError("the source was written by a newer version of Overstay")
            if c.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise StorageError("the source failed its integrity check")
    except sqlite3.DatabaseError:
        raise StorageError("the source is not a readable SQLite database") from None


def _copy(source: Path, destination: Path) -> None:
    """Consistent copy through SQLite's backup interface, then an atomic rename."""
    try:
        destination.parent.mkdir(parents=True, exist_ok=True)
        handle, temporary = tempfile.mkstemp(dir=destination.parent, suffix=".partial")
    except OSError:
        raise StorageError("the destination folder cannot be written") from None
    os.close(handle)
    try:
        with contextlib.closing(sqlite3.connect(source)) as reader, \
                contextlib.closing(sqlite3.connect(temporary)) as writer:
            reader.backup(writer)
        os.replace(temporary, destination)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def backup(database: str | Path, destination: str | Path) -> None:
    database, destination = Path(database), Path(destination)
    _validate_source(database)
    if destination.exists():
        raise StorageError("the backup file already exists; choose a new name")
    _copy(database, destination)


def restore(source: str | Path, database: str | Path, *, force: bool = False) -> None:
    """Replace the database with a validated backup. Stop the service first."""
    source, database = Path(source), Path(database)
    _validate_source(source)
    if database.exists():
        if not force:
            raise StorageError("the database already exists (use --force to replace it)")
        if os.path.samefile(source, database):
            raise StorageError("the source and the database are the same file")
        # Never replace a file that is not ours. One written by a newer version is ours:
        # replacing it with an older backup is how a rollback works.
        _validate_source(database, newer_is_fine=True)
    _copy(source, database)
    initialize(database)
