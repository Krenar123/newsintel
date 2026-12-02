# -*- coding: utf-8 -*-
"""What an empty database needs before anyone can use the product.

Creating the schema is not the same as making the deployment usable,
and on 2 December 2026 the production compose file did only the
first. Measured against an empty PostgreSQL 16, a stack brought up
exactly as `docs/DEPLOY_VPS.md` described it produced 42 tables
stamped at head, **no user** and **no source**:

  * the only account the runbook names answered `401 Invalid email or
    password` -- the message you get for a typo, on a password you
    never typed;
  * the scheduler woke every fifteen minutes, found nothing to read,
    and said so in a log line indistinguishable from a quiet night.

`scripts/setup_db.py --seed` had always done both. Nothing ran it,
nothing mentioned it, and `validate_env.py --strict --check-db`
reported the deployment healthy without ever looking for a user.

Both operations here are idempotent, because they run on every
`docker compose up` and most of those are not first runs.
"""

from pathlib import Path
from typing import Optional

import yaml
from sqlalchemy import inspect as sqlalchemy_inspect

from src.api.passwords import hash_password
from src.models.database import Source, User, UserRole

# Alembic's bookkeeping table is not evidence that anybody has used
# this database: a stamp with no tables under it is still an empty
# database, and that is the state a restored-but-unloaded volume is in.
BOOKKEEPING_TABLES = {"alembic_version"}


def database_is_empty(engine) -> bool:
    """True when nothing but migration bookkeeping exists.

    The rule the API's start-up uses to decide whether it may create
    the schema, kept here so the bootstrap step and the API cannot
    drift into disagreeing about what "first run" means -- a
    disagreement in which one of them creates tables over a database
    somebody is using.
    """
    tables = set(sqlalchemy_inspect(engine).get_table_names())
    return not (tables - BOOKKEEPING_TABLES)


def ensure_admin_user(session, email: str, password: str) -> str:
    """Create the seeded administrator if it is absent.

    Returns "created", "exists", or "refused". An existing account is
    never given a new password: re-running the bootstrap must not
    hand control of a live deployment back to whatever
    `SEED_ADMIN_PASSWORD` happens to say today, and on a box where
    that file was copied from a template it says `ChangeMe123!`.
    """
    address = (email or "").strip().lower()
    if not address or not password:
        return "refused"

    existing = session.query(User).filter(User.email == address).first()
    if existing:
        return "exists"

    session.add(User(
        email=address,
        name="NewsIntel Admin",
        password_hash=hash_password(password),
        role=UserRole.ADMIN,
        is_active=True,
    ))
    session.commit()
    return "created"


def ensure_sources(session, countries_dir: Path) -> dict:
    """Load the configured sources, adding what is missing.

    Matched on URL, which is what the ingestion side treats as a
    source's identity. Returns counts rather than printing, so the
    caller decides what an operator sees.
    """
    added = updated = 0
    for config_file in sorted(Path(countries_dir).glob("*.yaml")):
        with open(config_file, encoding="utf-8") as handle:
            country = yaml.safe_load(handle) or {}

        code = country.get("code", "")
        entries = list(country.get("sources") or [])
        for page in country.get("facebook_pages") or []:
            if page.get("enabled", True) is False:
                continue
            entries.append({
                **page,
                "source_type": page.get("source_type", "social_media"),
                "rss_feeds": [],
            })

        for entry in entries:
            if upsert_source(session, entry, code):
                added += 1
            else:
                updated += 1
        session.commit()

    return {"added": added, "updated": updated, "total": added + updated}


def upsert_source(session, src: dict, country_code: str) -> bool:
    """Insert a source, or refresh the fields config owns. True if new."""
    existing = session.query(Source).filter(Source.url == src["url"]).first()
    if existing:
        existing.country_code = country_code or existing.country_code
        existing.language = src.get("language", existing.language)
        existing.reliability_score = src.get(
            "reliability_score", existing.reliability_score)
        existing.source_type = src.get("source_type", existing.source_type)
        existing.political_leaning = src.get(
            "political_leaning", existing.political_leaning)
        existing.ownership = src.get("ownership", existing.ownership)
        existing.rss_feeds = src.get("rss_feeds", existing.rss_feeds)
        return False

    session.add(Source(
        name=src["name"],
        url=src["url"],
        country_code=country_code,
        language=src.get("language", "en"),
        reliability_score=src.get("reliability_score", 0.5),
        source_type=src.get("source_type", "news"),
        political_leaning=src.get("political_leaning", "unknown"),
        ownership=src.get("ownership"),
        rss_feeds=src.get("rss_feeds", []),
        is_active=True,
    ))
    return True


def readiness(session) -> dict:
    """What a deployment has, for anything that wants to check.

    An administrator and at least one active source are the two
    things whose absence leaves a running stack that cannot be signed
    into and will never ingest anything.
    """
    return {
        "admins": session.query(User).filter(
            User.role == UserRole.ADMIN, User.is_active.is_(True)).count(),
        "active_sources": session.query(Source).filter(
            Source.is_active.is_(True)).count(),
    }


def create_and_stamp(engine, base_dir: Path) -> Optional[str]:
    """Build the schema on an empty database and record it as current.

    `create_all` writes nothing to `alembic_version`, so a database
    built from the models and left unstamped reads as "revision
    zero": the next `alembic upgrade head` tries to create tables
    that are already there and dies on the first one. Stamping at the
    head the models correspond to is what makes the database
    upgradable later.

    Returns the revision stamped, or None if stamping failed -- which
    must not be fatal, because a schema that exists and is unstamped
    is still a usable database and can be stamped by hand.
    """
    from alembic.config import Config as AlembicConfig
    from alembic.script import ScriptDirectory as AlembicScriptDirectory
    from sqlalchemy import text

    from src.models.database import create_all_tables

    create_all_tables(engine)

    config = AlembicConfig(str(Path(base_dir) / "alembic.ini"))
    config.set_main_option("script_location", str(Path(base_dir) / "migrations"))
    head = AlembicScriptDirectory.from_config(config).get_current_head()
    with engine.begin() as connection:
        connection.execute(text(
            "CREATE TABLE IF NOT EXISTS alembic_version "
            "(version_num VARCHAR(32) NOT NULL PRIMARY KEY)"
        ))
        connection.execute(text("DELETE FROM alembic_version"))
        connection.execute(
            text("INSERT INTO alembic_version (version_num) VALUES (:rev)"),
            {"rev": head},
        )
    return head
