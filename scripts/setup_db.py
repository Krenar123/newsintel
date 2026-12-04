#!/usr/bin/env python3
"""
Setup the database — create all tables and seed initial sources.

Usage:
    python scripts/setup_db.py
    python scripts/setup_db.py --seed  # Also insert sources from country configs

For a deployment, use `scripts/bootstrap.py` instead. This one calls
`create_all` and stamps unconditionally, which is right for a fresh
development database and wrong for one that is already in use; the
bootstrap decides which case it is before touching anything.

The seeding itself is shared with the bootstrap, so the sources a
developer gets and the sources a deployment gets cannot drift apart.
"""

import sys
import argparse
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from config import settings
from src.operations.dsn import redact_url
from src.models.database import create_all_tables, get_engine, get_session_factory
from src.operations.first_run import (
    ensure_admin_user, ensure_sources,
)


def setup(seed: bool = False):
    """Create tables and optionally seed sources."""
    print(f"Connecting to: {redact_url(settings.database_url)}")

    engine = get_engine(settings.database_url)
    create_all_tables(engine)
    print("All tables created successfully.")
    stamp_migrations()

    if seed:
        Session = get_session_factory(engine)
        session = Session()
        seed_sources(session)
        seed_admin_user(session)
        session.close()

    engine.dispose()
    print("Done.")


def stamp_migrations():
    """Record the database as being at the latest migration.

    The tables were just created from the models, which is the same schema the
    baseline migration produces, so alembic should treat them as already
    applied rather than try to create them again.
    """
    from alembic import command
    from alembic.config import Config

    root = Path(__file__).parent.parent
    config = Config(str(root / "alembic.ini"))
    config.set_main_option("script_location", str(root / "migrations"))
    command.stamp(config, "head")
    print("Database stamped at the latest migration.")


def seed_sources(session):
    """Insert sources from country config files."""
    counts = ensure_sources(session, settings.countries_dir)
    print(f"  {counts['added']} source(s) added, "
          f"{counts['updated']} already present.")


def seed_admin_user(session):
    """Create the default local admin user if it does not exist."""
    state = ensure_admin_user(
        session, settings.seed_admin_email, settings.seed_admin_password)
    print(f"\nAdmin user {state}: {settings.seed_admin_email}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Setup NewsIntel database")
    parser.add_argument(
        "--seed", action="store_true",
        help="Seed sources from country configs",
    )
    args = parser.parse_args()
    setup(seed=args.seed)
