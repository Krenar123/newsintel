"""Worker threads must not outnumber the connections they can get."""

import pytest

from config import settings
from src.api import main
from src.models.database import get_engine

POSTGRES_URL = "postgresql://user:pw@localhost:5432/newsintel"


def test_server_engine_declares_an_explicit_pool():
    """SQLAlchemy's 5 + 10 default is well below the API's thread count."""
    engine = get_engine(POSTGRES_URL, pool_size=7, max_overflow=3, pool_timeout=11)
    try:
        assert engine.pool.size() == 7
        assert engine.pool._max_overflow == 3
        assert engine.pool._timeout == 11
    finally:
        engine.dispose()


def test_server_pool_defaults_beat_the_sqlalchemy_defaults():
    engine = get_engine(POSTGRES_URL)
    try:
        assert engine.pool.size() > 5
        assert engine.pool._recycle == 1800
    finally:
        engine.dispose()


@pytest.mark.parametrize("url", ["sqlite://", "sqlite:///file.db"])
def test_sqlite_keeps_its_own_pool_class(url):
    """An in-memory database uses a pool that takes no sizing arguments."""
    engine = get_engine(url, pool_size=7)
    try:
        assert engine.dialect.name == "sqlite"
    finally:
        engine.dispose()


def test_connection_ceiling_is_pool_plus_overflow():
    assert main._db_connection_ceiling() == (
        settings.db_pool_size + settings.db_max_overflow
    )


@pytest.mark.parametrize("pool_size,overflow", [(0, 0), (-5, 0)])
def test_connection_ceiling_is_never_zero(monkeypatch, pool_size, overflow):
    """A zero-token limiter would stall every sync route handler."""
    monkeypatch.setattr(settings, "db_pool_size", pool_size)
    monkeypatch.setattr(settings, "db_max_overflow", overflow)
    assert main._db_connection_ceiling() >= 1


def test_the_api_caps_threads_to_the_connection_ceiling(tmp_path, monkeypatch):
    """Surplus threads would queue on pool_timeout and fail the request."""
    import anyio
    import anyio.to_thread

    monkeypatch.setattr(settings, "database_url", f"sqlite:///{tmp_path / 'pool.db'}")
    observed = {}

    async def run_lifespan():
        async with main.lifespan(main.app):
            observed["tokens"] = (
                anyio.to_thread.current_default_thread_limiter().total_tokens
            )

    anyio.run(run_lifespan)
    assert observed["tokens"] == settings.db_pool_size + settings.db_max_overflow
