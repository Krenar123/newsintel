# -*- coding: utf-8 -*-
"""A database the API has started against drifts away from its migrations.

`create_all` creates tables that are absent, cannot add a column to a
table that exists, and writes nothing to `alembic_version`. Called on
every start, as the lifespan did, it produces a state nobody designed:

* every later migration's new **tables** present, because a start-up
  made them;
* every later migration's new **columns** missing, because `create_all`
  cannot add one;
* the version still naming an old revision, so `alembic upgrade head`
  dies on the first table that already exists.

The owner's own database was exactly there on 29 November 2026. Stamped
`3ed592c0780e`, eight revisions behind, and missing 22 things the
product reads — the whole `client_data_access` audit log, the whole
`brief_subscribers` consent list, the TOTP secret and confirmation, the
second-factor flag on a session, and the three identity-verification
columns. Four features that had shipped were absent from the data they
run on, and `alembic upgrade head` failed on
`table legal_articles already exists`.
"""

import datetime as dt

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import inspect, text

from src.models.database import (
    Base,
    Client,
    ClientType,
    SubscriptionPlan,
    create_all_tables,
    get_engine,
    get_session_factory,
)
from src.operations.schema_repair import inspect_drift, repair

def _head() -> str:
    """The migration head, read from the migrations rather than typed.

    This was `HEAD = "b4c1e7a90d32"`, written on the day that was the
    head. The next migration to land made the assertion below fail for
    a reason that had nothing to do with what it tests -- the start-up
    stamps whatever the head is, correctly, and the test said it was
    wrong because the string in the file had aged. A constant that has
    to be edited whenever the thing it describes changes is a test that
    expires, which this suite has already been bitten by once
    (tests/test_fixtures_travel.py).
    """
    from alembic.config import Config
    from alembic.script import ScriptDirectory
    from config import settings

    config = Config(str(settings.base_dir / "alembic.ini"))
    config.set_main_option("script_location", str(settings.base_dir / "migrations"))
    return ScriptDirectory.from_config(config).get_current_head()


HEAD = _head()


def _drifted(tmp_path, name="drifted.db"):
    """A database built the way a long-running one was: create_all, no
    stamp, and the columns later migrations would have added missing."""
    url = f"sqlite:///{tmp_path / name}"
    engine = get_engine(url)
    create_all_tables(engine)
    with engine.begin() as connection:
        # The index has to go first: SQLite refuses to drop a column an
        # index still names.
        connection.execute(text("DROP INDEX IF EXISTS ix_clients_identity_verified_at"))
        for table, column in (
            ("clients", "identity_verified_at"),
            ("clients", "verified_by"),
            ("clients", "verification_note"),
            ("users", "totp_secret"),
            ("users", "totp_confirmed_at"),
            ("auth_tokens", "second_factor_verified"),
        ):
            connection.execute(text(f'ALTER TABLE {table} DROP COLUMN {column}'))
        connection.execute(text("DROP TABLE IF EXISTS brief_subscribers"))
    return engine


class TestSeeingTheDrift:
    def test_the_missing_columns_are_found(self, tmp_path):
        engine = _drifted(tmp_path)
        addable, _ = inspect_drift(engine)
        described = " ".join(line for _, line, _ in addable)
        assert "clients.identity_verified_at" in described
        assert "users.totp_secret" in described
        assert "brief_subscribers" in described

    def test_a_database_that_matches_reports_nothing(self, tmp_path):
        engine = get_engine(f"sqlite:///{tmp_path / 'clean.db'}")
        create_all_tables(engine)
        addable, _ = inspect_drift(engine)
        assert addable == []

    def test_a_table_the_models_dropped_is_not_called_addable(self, tmp_path):
        """Dropping is never this script's decision.

        The owner's database carries `alerts` and `alert_notifications`
        from an older design. A repair that removed them would delete a
        politician's alert history on the strength of a comparison.
        """
        engine = get_engine(f"sqlite:///{tmp_path / 'extra.db'}")
        create_all_tables(engine)
        with engine.begin() as connection:
            connection.execute(text(
                "CREATE TABLE legacy_alerts (id INTEGER PRIMARY KEY, note TEXT)"
            ))
        addable, by_hand = inspect_drift(engine)
        assert addable == []
        assert any("legacy_alerts" in line for _, line, _ in by_hand)


class TestRepairing:
    def test_a_report_changes_nothing(self, tmp_path):
        engine = _drifted(tmp_path)
        before = {
            column["name"] for column in inspect(engine).get_columns("clients")
        }
        plan = repair(engine, apply=False)
        after = {
            column["name"] for column in inspect(engine).get_columns("clients")
        }
        assert plan.additive
        assert plan.applied == []
        assert before == after

    def test_applying_closes_the_gap(self, tmp_path):
        engine = _drifted(tmp_path)
        plan = repair(engine, apply=True, stamp_revision=HEAD, backup=False)
        assert plan.applied
        with engine.connect() as connection:
            remaining = compare_metadata(
                MigrationContext.configure(connection), Base.metadata
            )
        assert remaining == [], remaining

    def test_it_stamps_the_head_so_alembic_can_move_again(self, tmp_path):
        engine = _drifted(tmp_path)
        repair(engine, apply=True, stamp_revision=HEAD, backup=False)
        with engine.connect() as connection:
            version = connection.execute(
                text("SELECT version_num FROM alembic_version")
            ).scalar()
        assert version == HEAD

    def test_a_not_null_column_arrives_with_the_model_s_own_default(
        self, tmp_path,
    ):
        """Added nullable, the comparison still reports the table as
        wrong and the repair never finishes."""
        engine = _drifted(tmp_path)
        repair(engine, apply=True, stamp_revision=HEAD, backup=False)
        columns = {
            column["name"]: column
            for column in inspect(engine).get_columns("auth_tokens")
        }
        assert columns["second_factor_verified"]["nullable"] is False

    def test_the_rows_already_there_survive_it(self, tmp_path):
        engine = _drifted(tmp_path)
        # Written the way the rows in a drifted database were written:
        # through a schema that does not have the new columns. The ORM
        # cannot do it -- the model names columns the table lacks --
        # which is the whole reason those features were dead there.
        with engine.begin() as connection:
            connection.execute(text(
                "INSERT INTO clients (name, email, client_type, \"plan\", "
                "country_code, language, risk_tolerance, is_active, "
                "settings_json, created_at, updated_at) VALUES "
                "('Граѓански Фронт', 'front@example.com', 'POLITICAL_PARTY', "
                "'BASIC', 'mk', 'mk', 'balanced', 1, '{}', "
                "CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
            ))

        repair(engine, apply=True, stamp_revision=HEAD, backup=False)

        session = get_session_factory(engine)()
        try:
            account = session.query(Client).one()
            assert account.name == "Граѓански Фронт"
            # The column that was missing now exists and is unset,
            # which is the correct answer for a row that predates it.
            assert account.identity_verified_at is None
        finally:
            session.close()

    def test_a_backup_is_taken_before_anything_is_written(self, tmp_path):
        engine = _drifted(tmp_path, name="backed-up.db")
        plan = repair(engine, apply=True, stamp_revision=HEAD, backup=True)
        assert plan.backup_path
        import pathlib

        copy = pathlib.Path(plan.backup_path)
        assert copy.exists()
        # The copy is the database as it was: still missing the column.
        copied = get_engine(f"sqlite:///{copy}")
        assert "identity_verified_at" not in {
            column["name"] for column in inspect(copied).get_columns("clients")
        }


class TestTheStartupPath:
    def test_an_empty_database_is_created_and_stamped(self, tmp_path):
        from src.api import main

        engine = get_engine(f"sqlite:///{tmp_path / 'fresh.db'}")
        main._prepare_schema(engine)
        names = set(inspect(engine).get_table_names())
        assert "clients" in names
        with engine.connect() as connection:
            version = connection.execute(
                text("SELECT version_num FROM alembic_version")
            ).scalar()
        assert version == HEAD

    def test_a_database_with_tables_is_not_altered(self, tmp_path):
        """This is the behaviour that caused the drift.

        Creating the tables a later migration would have created, while
        leaving its columns off and its revision unrecorded, is how a
        database ends up impossible to migrate forward.
        """
        from src.api import main

        engine = _drifted(tmp_path)
        before = set(inspect(engine).get_table_names())
        main._prepare_schema(engine)
        after = set(inspect(engine).get_table_names())
        assert before == after
        assert "brief_subscribers" not in after


class TestItWillNotWriteUnbacked:
    """The step that makes the rest safe, in the place it matters most.

    `backup_sqlite` copies a local file and returns None for anything
    else, which is right: a managed PostgreSQL has provider snapshots
    and copying one from here would pretend to a guarantee this cannot
    give. Carrying on quietly from that None is what was wrong. The
    product is heading for a cloud database, and `--apply` there would
    have run with no copy taken and said nothing about it.
    """

    @pytest.fixture
    def nothing_to_copy(self, monkeypatch):
        """What a PostgreSQL engine produces: no file, so no copy.

        Patched rather than pointed at a real server, because the
        branch under test is "the copy step returned nothing", and
        that is what it returns for every database that is not a
        local file.
        """
        from src.operations import schema_repair

        monkeypatch.setattr(schema_repair, "backup_sqlite", lambda *a, **k: None)

    def test_it_refuses_when_it_cannot_take_a_copy(self, tmp_path, nothing_to_copy):
        from src.operations.schema_repair import NoBackupPossible

        engine = _drifted(tmp_path, name="unbackable.db")
        with pytest.raises(NoBackupPossible):
            repair(engine, apply=True, stamp_revision=HEAD, backup=True)

    def test_the_refusal_happens_before_anything_is_written(
        self, tmp_path, nothing_to_copy,
    ):
        from src.operations.schema_repair import NoBackupPossible

        engine = _drifted(tmp_path, name="untouched.db")
        before = {
            column["name"] for column in inspect(engine).get_columns("clients")
        }
        with pytest.raises(NoBackupPossible):
            repair(engine, apply=True, stamp_revision=HEAD, backup=True)
        after = {
            column["name"] for column in inspect(engine).get_columns("clients")
        }
        assert before == after

    def test_an_operator_who_took_a_snapshot_may_proceed(
        self, tmp_path, nothing_to_copy,
    ):
        engine = _drifted(tmp_path, name="snapshotted.db")
        plan = repair(
            engine, apply=True, stamp_revision=HEAD,
            backup=True, snapshot_confirmed=True,
        )
        assert plan.applied
        assert plan.backup_path is None

    def test_asking_for_no_backup_is_still_honoured(self, tmp_path):
        """An explicit --no-backup is a decision, not an oversight."""
        engine = _drifted(tmp_path, name="nobackup.db")
        plan = repair(engine, apply=True, stamp_revision=HEAD, backup=False)
        assert plan.applied
        assert plan.backup_path is None
