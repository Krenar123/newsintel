"""Migrations must stay in step with the models, or deploys drift silently."""

from pathlib import Path

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import inspect

from config import settings
from src.models.database import Base, create_all_tables, get_engine

ROOT = Path(__file__).resolve().parents[1]


def _alembic_config() -> Config:
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "migrations"))
    return config


@pytest.fixture
def migrated_url(tmp_path, monkeypatch):
    """A database built by running every migration, as a deploy would."""
    url = f"sqlite:///{tmp_path / 'migrated.db'}"
    monkeypatch.setattr(settings, "database_url", url)
    command.upgrade(_alembic_config(), "head")
    return url


def _table_shape(engine) -> dict:
    inspector = inspect(engine)
    return {
        table: sorted((c["name"], str(c["type"])) for c in inspector.get_columns(table))
        for table in inspector.get_table_names()
        if table != "alembic_version"
    }


def test_models_have_no_unmigrated_changes(migrated_url):
    """A model change without a migration would never reach production."""
    engine = get_engine(migrated_url)
    try:
        with engine.connect() as connection:
            context = MigrationContext.configure(
                connection, opts={"compare_type": True}
            )
            difference = compare_metadata(context, Base.metadata)
    finally:
        engine.dispose()
    assert not difference, (
        "The models and the migrations disagree. Run:\n"
        "  alembic revision --autogenerate -m '<what changed>'\n"
        f"Detected: {difference}"
    )


def test_migrations_build_the_same_schema_as_create_all(migrated_url, tmp_path):
    """An existing database can be stamped at the baseline rather than rebuilt."""
    created = get_engine(f"sqlite:///{tmp_path / 'created.db'}")
    migrated = get_engine(migrated_url)
    try:
        create_all_tables(created)
        assert _table_shape(created) == _table_shape(migrated)
    finally:
        created.dispose()
        migrated.dispose()


def test_there_is_exactly_one_base_revision():
    """Two roots mean `alembic upgrade head` is ambiguous."""
    from alembic.script import ScriptDirectory

    script = ScriptDirectory.from_config(_alembic_config())
    bases = script.get_bases()
    assert len(bases) == 1, f"expected one base revision, found {bases}"
