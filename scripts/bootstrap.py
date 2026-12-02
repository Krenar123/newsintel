#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Make a database usable: schema, sources, administrator.

Runs as a one-shot container before the API and the scheduler, so
that nobody has to remember it. It is idempotent -- most runs are not
first runs -- and it reports what it found rather than what it hoped.

    docker compose --env-file .env.production \\
        -f docker-compose.production.yml run --rm bootstrap

Why this exists: on 2 December 2026 the production stack was brought
up against an empty PostgreSQL 16 exactly as the runbook described.
It produced a correct 42-table schema, zero users and zero sources.
The administrator the runbook told you to sign in as answered
`401 Invalid email or password`, and the scheduler read forty-three
sites' worth of nothing, every fifteen minutes, in silence.

On a database that already has tables this creates nothing. It
checks the schema against the models and **stops** if columns are
missing, because the alternative -- starting the API over a schema
four shipped features read columns out of that are not there -- is
the failure this project has already had once, and it does not
announce itself.
"""

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy.exc import OperationalError

from config import settings
from src.models.database import get_engine, get_session_factory
from src.operations.first_run import (
    create_and_stamp, database_is_empty, ensure_admin_user, ensure_sources,
    readiness,
)
from src.operations.schema_repair import inspect_drift


def wait_for_database(url: str, attempts: int, delay: float):
    """Connect, retrying briefly.

    Compose's `depends_on: service_healthy` already waits for
    Postgres, but a restored volume replaying WAL can accept a
    connection a moment after `pg_isready` says yes.
    """
    last = None
    for attempt in range(1, attempts + 1):
        engine = get_engine(url)
        try:
            with engine.connect():
                return engine
        except OperationalError as error:
            last = error
            engine.dispose()
            if attempt < attempts:
                print(f"  database not ready yet (attempt {attempt}/{attempts})")
                time.sleep(delay)
    raise SystemExit(f"Could not reach the database: {last}")


def repair_command(engine) -> str:
    """The command that will actually work on this database.

    `repair_schema.py --apply` refuses on PostgreSQL: it cannot copy
    a file for a backup, and it is right not to proceed without one.
    So printing it bare next to the problem is a command that can
    only fail on the host it is being read on -- which is the mistake
    four admin panels made with hard-coded Windows paths, printed
    beside the problems they were meant to fix.
    """
    if engine.dialect.name == "sqlite":
        return "python scripts/repair_schema.py --apply"
    return ("python scripts/repair_schema.py --apply --snapshot-taken"
            "\n  (take your provider's snapshot first; --no-backup "
            "skips it)")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--allow-drift", action="store_true",
                        help="Continue even if the schema is behind the "
                             "models. Only after you have read what is "
                             "missing and judged it harmless.")
    parser.add_argument("--attempts", type=int, default=10)
    parser.add_argument("--delay", type=float, default=3.0)
    args = parser.parse_args()

    engine = wait_for_database(settings.database_url, args.attempts, args.delay)

    if database_is_empty(engine):
        head = create_and_stamp(engine, settings.base_dir)
        print(f"Schema created and stamped at {head}.")
    else:
        missing, by_hand = inspect_drift(engine)
        if missing or by_hand:
            print("The schema is behind the models:")
            for _, described, _ in (missing + by_hand)[:10]:
                print(f"  - {described}")
            print(f"\nFix it with:\n  {repair_command(engine)}")
            if not args.allow_drift:
                print("\nRefusing to continue. Starting the API over a "
                      "schema that is missing columns is the failure this "
                      "check exists for. Re-run with --allow-drift to "
                      "override.")
                return 1
        else:
            print("Schema is current.")

    session = get_session_factory(engine)()
    try:
        sources = ensure_sources(session, settings.countries_dir)
        print(f"Sources: {sources['added']} added, "
              f"{sources['updated']} already configured.")

        state = ensure_admin_user(
            session, settings.seed_admin_email, settings.seed_admin_password)
        if state == "created":
            print(f"Administrator created: {settings.seed_admin_email}")
            print("  Its password is SEED_ADMIN_PASSWORD in your env file, "
                  "and is deliberately not printed here.")
        elif state == "exists":
            print(f"Administrator already present: {settings.seed_admin_email}")
            print("  Its password was left alone. Re-running this must not "
                  "hand a live deployment back to whatever the env file "
                  "says today.")
        else:
            print("No administrator: SEED_ADMIN_EMAIL or SEED_ADMIN_PASSWORD "
                  "is empty. Nobody can sign in.")
            return 1

        counts = readiness(session)
        print(f"\nReady: {counts['admins']} administrator(s), "
              f"{counts['active_sources']} active source(s).")
        if not counts["admins"] or not counts["active_sources"]:
            return 1
    finally:
        session.close()
        engine.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
