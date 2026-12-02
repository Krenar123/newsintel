# -*- coding: utf-8 -*-
"""What an empty database needs before the product works.

Measured on 2 December 2026 against an empty PostgreSQL 16, with the
production compose file brought up exactly as `docs/DEPLOY_VPS.md`
described it:

    tables      : 42
    alembic ver : c7f2a914be05
    users       : 0
    sources     : 0

The schema was right. Nothing else was. Signing in as the only
account the runbook names returned `401 Invalid email or password` --
the message you get for a typo, on a password nobody had typed -- and
the scheduler woke every fifteen minutes to read a list of zero
sources. `validate_env.py --strict --check-db`, the runbook's own
verification step, reported the deployment healthy.

`scripts/setup_db.py --seed` had always done both jobs. Nothing ran
it and nothing mentioned it.
"""

from pathlib import Path

import pytest
import yaml
from sqlalchemy import text

from config import settings
from src.api.passwords import hash_password, verify_password
from src.models.database import (
    get_engine, get_session_factory, Source, User, UserRole,
)
from src.operations.first_run import (
    create_and_stamp, database_is_empty, ensure_admin_user, ensure_sources,
    readiness,
)

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def engine(tmp_path):
    engine = get_engine(f"sqlite:///{tmp_path}/first-run.db")
    yield engine
    engine.dispose()


@pytest.fixture
def session(engine):
    create_and_stamp(engine, ROOT)
    session = get_session_factory(engine)()
    yield session
    session.close()


class TestEmptyDatabaseRule:
    """One rule, because two would eventually disagree.

    The API's start-up decides whether it may build the schema; the
    bootstrap decides whether it may stamp one. If those answers ever
    differed, one of them would be creating tables over a database
    somebody is using.
    """

    def test_a_database_with_nothing_in_it_is_empty(self, engine):
        assert database_is_empty(engine) is True

    def test_a_bare_alembic_stamp_is_still_empty(self, engine):
        with engine.begin() as connection:
            connection.execute(text(
                "CREATE TABLE alembic_version "
                "(version_num VARCHAR(32) NOT NULL PRIMARY KEY)"))
            connection.execute(text(
                "INSERT INTO alembic_version VALUES ('abc123')"))
        assert database_is_empty(engine) is True, (
            "A restored volume that has not been loaded yet is stamped and "
            "empty; treating it as in-use leaves it with no schema.")

    def test_one_real_table_means_in_use(self, engine):
        with engine.begin() as connection:
            connection.execute(text("CREATE TABLE users (id INTEGER)"))
        assert database_is_empty(engine) is False

    def test_the_api_asks_this_module_rather_than_deciding_again(self):
        source = (ROOT / "src" / "api" / "main.py").read_text(encoding="utf-8")
        body = source[source.index("def _prepare_schema("):
                      source.index("async def lifespan(")]
        assert "database_is_empty(engine)" in body
        assert "get_table_names()" not in body, (
            "A second copy of the empty-database rule, in the one place "
            "that must agree with the bootstrap.")


class TestCreateAndStamp:
    def test_it_stamps_the_head_revision(self, engine):
        """An unstamped schema reads as revision zero, and the next
        `alembic upgrade head` dies on the first table that is
        already there."""
        head = create_and_stamp(engine, ROOT)
        assert head
        with engine.connect() as connection:
            stamped = connection.execute(
                text("SELECT version_num FROM alembic_version")).scalar()
        assert stamped == head

    def test_it_leaves_exactly_one_revision_row(self, engine):
        create_and_stamp(engine, ROOT)
        with engine.connect() as connection:
            assert connection.execute(
                text("SELECT COUNT(*) FROM alembic_version")).scalar() == 1

    def test_it_builds_the_tables(self, engine):
        create_and_stamp(engine, ROOT)
        assert not database_is_empty(engine)


class TestPasswordHashing:
    @pytest.mark.parametrize("stored", [
        "", "nonsense", "pbkdf2_sha256$120000$onlythree",
        "argon2$120000$salt$digest", None, 12345,
    ])
    def test_a_hash_column_holding_anything_else_is_a_failed_sign_in(self, stored):
        """Not a 500, which would tell the caller their input was
        interesting."""
        assert verify_password("x", stored) is False


class TestAdministrator:
    def test_an_empty_database_gets_an_administrator(self, session):
        assert ensure_admin_user(session, "owner@example.invalid", "pw-123") == "created"
        user = session.query(User).one()
        assert user.email == "owner@example.invalid"
        assert user.role == UserRole.ADMIN
        assert user.is_active is True

    def test_the_stored_hash_is_one_the_api_accepts(self, session):
        ensure_admin_user(session, "owner@example.invalid", "pw-123")
        stored = session.query(User).one().password_hash
        assert verify_password("pw-123", stored) is True
        assert verify_password("pw-124", stored) is False

    def test_the_address_is_lowercased(self, session):
        ensure_admin_user(session, "Owner@Example.Invalid", "pw-123")
        assert session.query(User).one().email == "owner@example.invalid"

    def test_running_it_again_creates_nothing(self, session):
        ensure_admin_user(session, "owner@example.invalid", "pw-123")
        assert ensure_admin_user(session, "owner@example.invalid", "pw-123") == "exists"
        assert session.query(User).count() == 1

    def test_an_existing_account_keeps_its_own_password(self, session):
        """Every `docker compose up` runs the bootstrap again.

        If that re-applied SEED_ADMIN_PASSWORD, the password of a live
        deployment would be whatever the env file on the box says --
        and on a box where that file came from the template, it says
        `ChangeMe123!`.
        """
        ensure_admin_user(session, "owner@example.invalid", "the-real-one")
        ensure_admin_user(session, "owner@example.invalid", "ChangeMe123!")
        stored = session.query(User).one().password_hash
        assert verify_password("the-real-one", stored) is True
        assert verify_password("ChangeMe123!", stored) is False

    @pytest.mark.parametrize("email,password", [
        ("", "pw-123"), ("owner@example.invalid", ""), ("   ", "pw-123"),
    ])
    def test_it_refuses_rather_than_making_an_account_nobody_can_use(
            self, session, email, password):
        assert ensure_admin_user(session, email, password) == "refused"
        assert session.query(User).count() == 0


class TestSources:
    def test_the_configured_sources_are_loaded(self, session):
        counts = ensure_sources(session, settings.countries_dir)
        assert counts["added"] == session.query(Source).count()
        assert counts["added"] > 0, (
            "No sources means the scheduler reads nothing, every fifteen "
            "minutes, and says so in a line that looks like a quiet night.")
        assert counts["updated"] == 0

    def test_the_count_matches_the_country_config(self, session):
        config = yaml.safe_load(
            (settings.countries_dir / "north_macedonia.yaml").read_text(encoding="utf-8"))
        expected = len(config.get("sources") or []) + len([
            page for page in (config.get("facebook_pages") or [])
            if page.get("enabled", True) is not False])
        assert ensure_sources(session, settings.countries_dir)["added"] == expected

    def test_running_it_again_adds_nothing(self, session):
        first = ensure_sources(session, settings.countries_dir)
        second = ensure_sources(session, settings.countries_dir)
        assert second["added"] == 0
        assert second["updated"] == first["added"]
        assert session.query(Source).count() == first["added"]

    def test_a_disabled_facebook_page_is_not_loaded(self, session, tmp_path):
        (tmp_path / "x.yaml").write_text(yaml.safe_dump({
            "code": "mk", "sources": [],
            "facebook_pages": [
                {"name": "On", "url": "https://fb.test/on", "enabled": True},
                {"name": "Off", "url": "https://fb.test/off", "enabled": False},
            ],
        }), encoding="utf-8")
        assert ensure_sources(session, tmp_path)["added"] == 1
        assert session.query(Source).one().url == "https://fb.test/on"


class TestReadiness:
    """The two absences that leave a running stack unusable."""

    def test_a_schema_with_no_data_reports_neither(self, session):
        assert readiness(session) == {"admins": 0, "active_sources": 0}

    def test_a_bootstrapped_database_reports_both(self, session):
        ensure_admin_user(session, "owner@example.invalid", "pw-123")
        ensure_sources(session, settings.countries_dir)
        counts = readiness(session)
        assert counts["admins"] == 1
        assert counts["active_sources"] > 0

    def test_a_deactivated_administrator_does_not_count(self, session):
        ensure_admin_user(session, "owner@example.invalid", "pw-123")
        session.query(User).one().is_active = False
        session.commit()
        assert readiness(session)["admins"] == 0

    def test_a_non_admin_user_does_not_count(self, session):
        session.add(User(email="client@example.invalid", name="Client",
                         password_hash=hash_password("pw"),
                         role=UserRole.CLIENT, is_active=True))
        session.commit()
        assert readiness(session)["admins"] == 0
