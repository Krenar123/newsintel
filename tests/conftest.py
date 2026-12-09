"""Keep the test suite out of the developer's own database.

`src.api.main`'s lifespan calls `create_all_tables(engine)` against
`settings.database_url`, and with no `.env` that resolves to
`data/newsintel.db` -- the file holding this machine's legal corpus.
Every run of the suite that started the app was therefore issuing
CREATE TABLE against it. Nothing was written and nothing was lost, but
the file changed, and a test run that modifies the thing it is testing
around is a trap waiting for somebody: the next schema change that
needs a data migration would run as a bare create against real data.

Pointing the setting at a throwaway file before any test module is
imported costs nothing and ends it. Tests that want their own database
go on building one with `get_engine(f"sqlite:///{tmp_path}/x.db")` as
they already do; this only governs the default.
"""

import tempfile
from pathlib import Path

import pytest

from config import settings

_SUITE_DB = Path(tempfile.gettempdir()) / "newsintel-test-suite.db"

# Set at import time, not in a fixture: test modules call
# `from src.api.main import app` at module scope, and a fixture would
# run too late to matter.
settings.database_url = f"sqlite:///{_SUITE_DB}"


# The second factor is on by default in the product, because this holds a
# politician's attack list and their unsent drafts. It is off for the
# suite: sixty-five existing tests log in as staff to exercise war rooms
# and briefings, and making each of them enrol a TOTP secret would turn
# them into tests about TOTP. The control itself is exercised in
# tests/test_two_factor.py, which switches it back on.
settings.require_second_factor_for_staff = False
settings.require_second_factor_for_plans = ""

# No test sends a billable request, ever. `config` reads `.env`, so on a
# machine where the owner has configured a real key -- which is now the
# normal state, not an exotic one -- any test that builds a plain
# `EntityExtractor` would call the API for real: non-deterministic,
# network-dependent, and billed to whoever ran `pytest`. One run of the
# suite spent $0.000221 before this existed, which is cheap only because
# the suite is small and the arm is new.
#
# Tests that mean to exercise the model path inject a fake client and
# pass `enabled=True` explicitly, which still works with this off.
#
# Every switch that can turn a test into a paid request, not only the
# one that caught us: guarding the instance rather than the property is
# how this project keeps rediscovering the same bug.
settings.enable_llm_ner = False
settings.enable_ai_summaries = False
settings.enable_ai_intelligence = False
settings.ai_api_key = None
settings.anthropic_api_key = None


@pytest.fixture(scope="session", autouse=True)
def _suite_database():
    """Start from an empty file and leave none behind."""
    _SUITE_DB.unlink(missing_ok=True)
    yield
    _SUITE_DB.unlink(missing_ok=True)
