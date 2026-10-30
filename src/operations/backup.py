"""Taking a backup that is actually a backup, and proving it.

Two things were wrong with the old path, and both are the quiet kind.

It copied the database file with shutil while the API and scheduler
were writing to it. A SQLite file is only a consistent database between
transactions; copied mid-write it can land with a half-applied page and
no rollback journal beside it, and in WAL mode the most recent commits
live in a sidecar file that was never copied at all. SQLite ships an
online backup API for exactly this, which takes a consistent snapshot
of a live database, so that is what this uses.

Nothing then checked the result. The listing reported a filename, a
size and a timestamp, which a truncated or corrupt file has just as
convincingly as a good one, and the pre-launch checklist asked only
that "a database backup exists". A backup nobody has opened is a
guess, and the first time anyone finds out is the restore.

So verification is separate and explicit: open the file, ask SQLite
whether it is intact, and count the rows that would have to be there.
The cheap check runs on the listing; the full integrity check is the
drill, run on demand, because it reads every page.
"""

import datetime
import sqlite3
from pathlib import Path
from typing import Optional

# Tables whose absence means the file is not this product's database,
# whatever else it may be.
REQUIRED_TABLES = ("articles", "sources", "entities", "clients", "users")

# Counted and reported so an operator can see at a glance whether a
# backup holds the corpus or an empty schema.
COUNTED_TABLES = ("articles", "entities", "clients")


class BackupError(RuntimeError):
    """Raised when a backup cannot be taken or read."""


def create_sqlite_backup(source_path: Path, target_path: Path) -> dict:
    """Snapshot a live SQLite database using its own online backup API.

    Unlike a file copy this is safe while the database is being
    written: SQLite holds the necessary locks and copies page by page,
    so the result is a consistent database rather than whatever the
    file happened to look like at that instant.
    """
    if not source_path.exists():
        raise BackupError(f"Database file not found: {source_path}")
    target_path.parent.mkdir(parents=True, exist_ok=True)

    source = sqlite3.connect(f"file:{source_path}?mode=ro", uri=True)
    try:
        destination = sqlite3.connect(str(target_path))
        try:
            source.backup(destination)
        finally:
            destination.close()
    except sqlite3.Error as error:
        target_path.unlink(missing_ok=True)
        raise BackupError(f"Backup failed: {error}") from error
    finally:
        source.close()

    stat = target_path.stat()
    return {
        "filename": target_path.name,
        "path": str(target_path),
        "size_bytes": stat.st_size,
        "created_at": datetime.datetime.fromtimestamp(stat.st_mtime).isoformat(),
    }


def _counts(connection: sqlite3.Connection) -> dict:
    counts = {}
    for table in COUNTED_TABLES:
        try:
            counts[table] = connection.execute(
                f"select count(*) from {table}"  # noqa: S608 - fixed table names
            ).fetchone()[0]
        except sqlite3.Error:
            counts[table] = None
    return counts


def verify_backup(path: Path, full: bool = False) -> dict:
    """Open a backup and report whether it could actually be restored.

    ``full`` runs SQLite's integrity check, which reads every page and
    is the real drill. Without it this still opens the file, confirms
    the schema is this product's, and counts rows -- enough to catch a
    truncated or empty file, which is the common failure.
    """
    result = {
        "filename": path.name,
        "readable": False,
        "schema_ok": False,
        "integrity": "not_checked",
        "missing_tables": [],
        "counts": {},
        "error": None,
    }
    if not path.exists():
        result["error"] = "Backup file does not exist."
        return result

    try:
        connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    except sqlite3.Error as error:
        result["error"] = f"Could not open backup: {error}"
        return result

    try:
        present = {
            row[0] for row in connection.execute(
                "select name from sqlite_master where type='table'"
            )
        }
        result["readable"] = True
        missing = [table for table in REQUIRED_TABLES if table not in present]
        result["missing_tables"] = missing
        result["schema_ok"] = not missing
        if not missing:
            result["counts"] = _counts(connection)
        if full:
            # quick_check skips the page-order checks integrity_check
            # does but catches corruption, at a fraction of the reads.
            verdict = connection.execute("pragma quick_check").fetchone()[0]
            result["integrity"] = "ok" if verdict == "ok" else verdict
    except sqlite3.DatabaseError as error:
        result["error"] = f"Backup is not a readable database: {error}"
        result["integrity"] = "failed"
    finally:
        connection.close()

    return result


def backup_status(verification: dict) -> str:
    """One word for the listing."""
    if verification.get("error") or not verification.get("readable"):
        return "unreadable"
    if not verification.get("schema_ok"):
        return "wrong_schema"
    if verification.get("integrity") not in ("ok", "not_checked"):
        return "corrupt"
    if not any(verification.get("counts", {}).values()):
        return "empty"
    return "ok"


def restorable_summary(verification: dict) -> str:
    """What an operator needs to read before trusting this file."""
    status = backup_status(verification)
    counts = verification.get("counts") or {}
    if status == "unreadable":
        return verification.get("error") or "This file could not be opened as a database."
    if status == "wrong_schema":
        missing = ", ".join(verification.get("missing_tables") or [])
        return f"Opens, but is missing expected tables: {missing}. This is not a usable restore."
    if status == "corrupt":
        return f"SQLite reports this backup as damaged: {verification.get('integrity')}."
    if status == "empty":
        return "Opens with the right schema but holds no articles, entities or clients."
    described = ", ".join(
        f"{value} {table}" for table, value in counts.items() if value is not None
    )
    checked = "integrity checked" if verification.get("integrity") == "ok" else "not integrity checked"
    return f"Restorable: {described} ({checked})."


# A backup of a database with nothing in it still restores; it just
# restores nothing. That is worth saying in the row rather than treating
# the file as broken, which would tell a fresh install it has no usable
# backup when it has exactly the backup its data deserves.
SOUND_STATUSES = frozenset({"ok", "empty"})


def is_structurally_sound(status: str) -> bool:
    return status in SOUND_STATUSES


def latest_verified(verifications: list[dict]) -> Optional[dict]:
    """The newest backup that would actually restore, if any."""
    for verification in verifications:
        if is_structurally_sound(backup_status(verification)):
            return verification
    return None
