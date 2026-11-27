"""The suite must not open the database somebody is actually using.

`src.api.main`'s lifespan calls `create_all_tables` against
`settings.database_url`. With no `.env` that is `data/newsintel.db`,
so every run of this suite that started the app issued CREATE TABLE
against the developer's own file. It was found on 28 November 2026 by
checking the file's size after a run and finding three new tables in
it that the day's work had added to the models.

Nothing was written and nothing was lost. The reason to fix it anyway
is the next one: a schema change that needs a data migration would run
here as a bare create against real rows, and the first sign of it
would be production.
"""

from pathlib import Path

from config import settings


def test_the_suite_does_not_point_at_the_project_database():
    configured = Path(settings.database_url.replace("sqlite:///", "")).resolve()
    project_data = (Path(__file__).resolve().parent.parent / "data").resolve()

    assert project_data not in configured.parents, (
        f"The suite is configured to use {configured}, which is inside the "
        "project's own data directory. tests/conftest.py exists to stop that."
    )


def test_the_app_starts_against_the_suite_database():
    """Not just the setting: the thing that actually opens a file."""
    from fastapi.testclient import TestClient

    from src.api import main

    with TestClient(main.app):
        url = str(main.engine.url)

    assert "newsintel-test-suite" in url, url
