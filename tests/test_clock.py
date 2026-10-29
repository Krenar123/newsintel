"""The application's clock stays naive, deliberately."""

import ast
import datetime
import pathlib

from src.clock import utc_now
from src.models.database import (
    LoginAttempt,
    create_all_tables,
    get_engine,
    get_session_factory,
)

ROOT = pathlib.Path(__file__).resolve().parent.parent
SOURCE_DIRECTORIES = ("src", "scripts", "tests", "config", "migrations")


def _calls_utcnow(source: str) -> bool:
    """A real call, not a docstring that explains why there are none."""
    return any(
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "utcnow"
        for node in ast.walk(ast.parse(source))
    )


def test_utc_now_is_naive():
    """An aware value here would raise TypeError against every stored column."""
    assert utc_now().tzinfo is None


def test_utc_now_is_actually_utc():
    reference = datetime.datetime.now(datetime.UTC).replace(tzinfo=None)

    assert abs((utc_now() - reference).total_seconds()) < 5


def test_utc_now_subtracts_from_a_stored_timestamp(tmp_path):
    """The contract that matters: arithmetic against a value read back out."""
    engine = get_engine(f"sqlite:///{tmp_path / 'clock.db'}")
    create_all_tables(engine)
    session = get_session_factory(engine)()
    try:
        session.add(LoginAttempt(attempt_key="key", attempted_at=utc_now()))
        session.commit()
        stored = session.query(LoginAttempt).one().attempted_at

        assert (utc_now() - stored).total_seconds() >= 0
    finally:
        session.close()


def test_no_module_calls_the_deprecated_utcnow():
    """datetime.utcnow() is removed in a future Python, and reintroducing one
    reintroduces a value this helper exists to keep consistent."""
    offenders = [
        str(path.relative_to(ROOT))
        for directory in SOURCE_DIRECTORIES
        for path in (ROOT / directory).rglob("*.py")
        if _calls_utcnow(path.read_text(encoding="utf-8"))
    ]

    assert offenders == []
