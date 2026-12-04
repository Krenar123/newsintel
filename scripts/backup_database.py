#!/usr/bin/env python3
"""Create a timestamped database backup for SQLite or PostgreSQL."""

import argparse
import os
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from config import settings
from src.operations.dsn import redact_url, split_password
from src.clock import utc_now


def find_postgres_tool(name: str) -> str | None:
    """Find PostgreSQL client tools on PATH or in standard Windows installs."""
    on_path = shutil.which(name)
    if on_path:
        return on_path
    if sys.platform == "win32":
        program_files = Path("C:/Program Files/PostgreSQL")
        matches = sorted(
            program_files.glob(f"*/bin/{name}.exe"),
            reverse=True,
        )
        if matches:
            return str(matches[0])
    return None


def major_version(text: str) -> int | None:
    """The major number out of a version string.

    `pg_dump (PostgreSQL) 17.12 (Debian 17.12-0+deb13u1)` -> 17
    `16.16`                                               -> 16
    `18beta1`                                             -> 18

    Parenthesised parts go first, so that a distribution's own
    version in a trailing `(Debian ...)` cannot be read as the
    server's. The first version of this took everything after the
    last `)`, which on that banner is the empty string -- so it
    returned None and the check below silently did nothing, which is
    the failure mode a version check exists to prevent.
    """
    import re
    stripped = re.sub(r"\([^)]*\)", " ", text or "")
    match = re.search(r"\b(\d+)", stripped)
    return int(match.group(1)) if match else None


def client_major(tool: str) -> int | None:
    try:
        out = subprocess.run([tool, "--version"], capture_output=True,
                             text=True, timeout=20, check=True).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    return major_version(out)


def server_major(url: str) -> int | None:
    try:
        from sqlalchemy import create_engine, text as sql
        engine = create_engine(url)
        with engine.connect() as conn:
            return major_version(conn.execute(sql("show server_version")).scalar())
    except Exception:
        return None


def version_skew(tool: str, url: str) -> tuple[int | None, int | None]:
    """(client, server) majors, for a caller that must refuse on skew.

    A dump written by a newer pg_dump cannot be restored into an older
    server: the prologue carries settings the server has never heard
    of. On 4 December 2026 a client 17 dump of this server 16 failed
    with `unrecognized configuration parameter "transaction_timeout"`
    -- at restore time, which is the worst moment to learn it.
    """
    return client_major(tool), server_major(url)


def main() -> int:
    parser = argparse.ArgumentParser(description="Back up the configured NewsIntel database")
    parser.add_argument("--output-dir", default=str(settings.base_dir / "data" / "backups"))
    parser.add_argument("--label", default="manual")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--allow-version-skew", action="store_true",
                        help="back up even when pg_dump and the server disagree on major version")
    args = parser.parse_args()

    output_dir = Path(args.output_dir)
    stamp = utc_now().strftime("%Y%m%d_%H%M%S")
    label = sanitize_label(args.label)
    database_url = settings.database_url

    if database_url.startswith("sqlite:///"):
        source = Path(database_url.replace("sqlite:///", "", 1))
        target = output_dir / f"newsintel-{label}-{stamp}.db"
        print(f"SQLite source: {source}")
        print(f"Backup target: {target}")
        if args.dry_run:
            return 0
        if not source.exists():
            print(f"ERROR: database file does not exist: {source}", file=sys.stderr)
            return 1
        output_dir.mkdir(parents=True, exist_ok=True)
        # SQLite's backup API creates a transactionally consistent snapshot
        # while ingestion/API processes may still have the database open.
        with sqlite3.connect(source) as source_db, sqlite3.connect(target) as target_db:
            source_db.backup(target_db)
        print(f"Backup created: {target}")
        return 0

    if database_url.startswith((
        "postgresql://",
        "postgresql+psycopg2://",
        "postgresql+psycopg://",
        "postgres://",
    )):
        target = output_dir / f"newsintel-{label}-{stamp}.dump"
        pg_dump = find_postgres_tool("pg_dump")
        dump_url = database_url.replace(
            "postgresql+psycopg2://", "postgresql://", 1
        ).replace("postgresql+psycopg://", "postgresql://", 1)
        # The password goes in the environment, never in argv: a URL
        # carrying it is readable by any user on the box via `ps`, and
        # it lands in anything that echoes the command first.
        connect_url, password = split_password(dump_url)
        command = [pg_dump or "pg_dump", "--format=custom", "--file", str(target), connect_url]
        print("PostgreSQL backup command:")
        print(" ".join(command))
        if password:
            print("  (PGPASSWORD is taken from DATABASE_URL and passed in the environment)")
        if args.dry_run:
            return 0
        if pg_dump is None:
            print("ERROR: pg_dump could not be found.", file=sys.stderr)
            return 1
        client, server = version_skew(pg_dump, database_url)
        if client and server and client != server and not args.allow_version_skew:
            print(
                f"ERROR: pg_dump is {client} and the server is {server}.\n"
                f"  A dump written by a different major version may not "
                f"restore into this server;\n"
                f"  on 4 December 2026 a 17 client against a 16 server "
                f"produced a backup that\n"
                f"  failed at restore with "
                f'"unrecognized configuration parameter".\n'
                f"  Install postgresql-client-{server}, or pass "
                f"--allow-version-skew if you have\n"
                f"  confirmed the dump restores where you need it.",
                file=sys.stderr,
            )
            return 1
        output_dir.mkdir(parents=True, exist_ok=True)
        env = dict(os.environ)
        if password:
            env["PGPASSWORD"] = password
        subprocess.run(command, check=True, env=env)
        print(f"Backup created: {target}")
        return 0

    print(f"ERROR: unsupported DATABASE_URL scheme: {redact_url(database_url)}",
          file=sys.stderr)
    return 1


def sanitize_label(value: str) -> str:
    cleaned = "".join(char if char.isalnum() or char in {"-", "_"} else "-" for char in value.strip())
    return cleaned.strip("-_")[:40] or "manual"


if __name__ == "__main__":
    raise SystemExit(main())
