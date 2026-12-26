"""SQLite persistence (standard library only).

Evidence, evaluations and analyst reviews are append-only: database triggers
refuse updates and deletes. A changed case is a new evidence version, and a
changed judgment is a new review revision.

Migrations are ordered lists of statements. ``PRAGMA user_version`` records how
many have been applied.

The files hold evidence, so only their owner may read them. A backup is checked
before it is used: its tables and triggers, its links and the hash of every
evidence document.
"""

import contextlib
import hashlib
import json
import os
import sqlite3
import tempfile
from collections.abc import Iterator
from pathlib import Path

from .errors import InputError
from .loader import parse_json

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


def _make_folder(folder: Path) -> None:
    """A folder made here is private. One that exists keeps the permissions its owner chose."""
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)


def _make_private(path: Path) -> None:
    """Take read and write access from everybody else. SQLite's own side files copy the mode."""
    mode = path.stat().st_mode
    if mode & 0o077:
        path.chmod(mode & 0o700)


def initialize(path: str | Path) -> None:
    """Create the database, or upgrade an older one."""
    path = Path(path)
    try:
        _make_folder(path.parent)
        with contextlib.suppress(FileExistsError):
            os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
        with contextlib.closing(_open(path)) as connection:
            _check_ownership(connection)
            _make_private(path)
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


def document_hash(data: object) -> str:
    """The identity of an evidence document: equal content gives an equal hash."""
    canonical = json.dumps(data, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _schema(connection: sqlite3.Connection) -> set[tuple]:
    return {tuple(row) for row in connection.execute(
        "SELECT type, name, tbl_name, sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'")}


def _check_content(connection: sqlite3.Connection) -> None:
    """Refuse a backup that lost its protections or whose evidence was altered.

    This finds damage and careless edits. Somebody who can write the file can also write a
    matching hash, so it does not prove who made the backup.
    """
    with contextlib.closing(sqlite3.connect(":memory:", isolation_level=None)) as fresh:
        migrate(fresh, _pragma(connection, "user_version"))
        if _schema(connection) != _schema(fresh):
            raise StorageError("the source does not have the tables and protections of Overstay")
    if connection.execute("PRAGMA foreign_key_check").fetchone():
        raise StorageError("the source holds records that belong to nothing")
    for sha256, document in connection.execute("SELECT sha256, document FROM evidence_versions"):
        try:
            same = document_hash(parse_json(document)) == sha256
        except (InputError, TypeError):
            same = False
        if not same:
            raise StorageError("the source holds evidence that was changed after its import")


def _validate(path: Path, name: str = "the source", *, replaced: bool = False) -> None:
    """Check a file before it is copied, or before it is ``replaced``."""
    if not path.is_file():
        raise StorageError(f"{name} does not exist or is not a file")
    keep = "; nothing was changed. Move it away to continue" if replaced else ""
    try:
        with contextlib.closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)) as c:
            if _pragma(c, "application_id") != APPLICATION_ID:
                raise StorageError(f"{name} is not an Overstay database{keep}")
            if _pragma(c, "user_version") > len(MIGRATIONS) and not replaced:
                raise StorageError(f"{name} was written by a newer version of Overstay")
            if c.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise StorageError(f"{name} failed its integrity check{keep}")
            if not replaced:
                _check_content(c)
    except sqlite3.DatabaseError:
        raise StorageError(f"{name} is damaged or not a SQLite database{keep}") from None


def _settle(database: Path) -> None:
    """Let SQLite finish or undo what a crash interrupted, before the file is replaced.

    Otherwise the leftover journal would be applied to the restored file. Somebody else's file
    is not opened for that; the check that follows refuses it.
    """
    with open(database, "rb") as handle:
        header = handle.read(72)
    if header[68:72] != APPLICATION_ID.to_bytes(4, "big"):
        return
    with contextlib.suppress(sqlite3.DatabaseError), contextlib.closing(_open(database)) as c:
        c.execute("SELECT count(*) FROM sqlite_master").fetchone()
    if any(Path(f"{database}{end}").exists() for end in ("-journal", "-wal")):
        raise StorageError("the database is in use or was left by a crash; stop the service, or "
                           "move the database and the files beside it away")


def _copy(source: Path, destination: Path) -> None:
    """Consistent copy through SQLite's backup interface, then an atomic rename."""
    try:
        _make_folder(destination.parent)
        handle, temporary = tempfile.mkstemp(dir=destination.parent, suffix=".partial")
    except OSError:
        raise StorageError("the destination folder cannot be written") from None
    os.close(handle)
    try:
        with contextlib.closing(sqlite3.connect(source)) as reader, \
                contextlib.closing(sqlite3.connect(temporary)) as writer:
            reader.backup(writer)
        with open(temporary, "rb") as written:
            os.fsync(written.fileno())
        os.replace(temporary, destination)
    except (OSError, sqlite3.DatabaseError):
        raise StorageError("the copy could not be written; nothing was replaced") from None
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def backup(database: str | Path, destination: str | Path) -> None:
    database, destination = Path(database), Path(destination)
    _validate(database, "the database")
    if destination.exists() or destination.is_symlink():
        raise StorageError("the backup file already exists; choose a new name")
    _copy(database, destination)


def restore(source: str | Path, database: str | Path, *, force: bool = False) -> None:
    """Replace the database with a validated backup. Stop the service first."""
    source, database = Path(source), Path(database)
    _validate(source)
    if database.exists():
        if not force:
            raise StorageError("the database already exists (use --force to replace it)")
        if os.path.samefile(source, database):
            raise StorageError("the source and the database are the same file")
        # Never replace a file that is not ours. One written by a newer version is ours:
        # replacing it with an older backup is how a rollback works.
        _settle(database)
        _validate(database, "the existing database", replaced=True)
    elif any(Path(f"{database}{end}").exists() for end in ("-journal", "-wal")):
        raise StorageError("files of an earlier database are left beside this name; move them away")
    _copy(source, database)
    initialize(database)
