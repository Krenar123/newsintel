"""A backup nobody has opened is a guess.

The old path copied the live database with shutil, which is only safe
between transactions -- mid-write it can land with a half-applied page,
and in WAL mode the newest commits live in a sidecar that was never
copied. Then nothing checked the result: the listing showed a
filename, a size and a timestamp, which a truncated file has just as
convincingly as a good one, and the pre-launch checklist asked only
that a backup exist.
"""

import sqlite3
import threading
from pathlib import Path

import pytest

from src.operations.backup import (
    BackupError,
    backup_status,
    create_sqlite_backup,
    latest_verified,
    restorable_summary,
    verify_backup,
)

SCHEMA = """
create table articles (id integer primary key, title text);
create table sources (id integer primary key, name text);
create table entities (id integer primary key, name text);
create table clients (id integer primary key, name text);
create table users (id integer primary key, email text);
"""


@pytest.fixture
def database(tmp_path) -> Path:
    path = tmp_path / "live.db"
    connection = sqlite3.connect(path)
    connection.executescript(SCHEMA)
    connection.executemany("insert into articles (title) values (?)",
                           [(f"Article {i}",) for i in range(25)])
    connection.execute("insert into entities (name) values ('Mickoski')")
    connection.execute("insert into clients (name) values ('Office')")
    connection.commit()
    connection.close()
    return path


def test_a_backup_round_trips_the_rows(database, tmp_path):
    target = tmp_path / "backups" / "copy.db"

    created = create_sqlite_backup(database, target)

    assert created["filename"] == "copy.db"
    assert created["size_bytes"] > 0
    restored = sqlite3.connect(target)
    assert restored.execute("select count(*) from articles").fetchone()[0] == 25
    restored.close()


def test_a_backup_of_a_database_being_written_is_still_consistent(database, tmp_path):
    """The reason for using SQLite's own API instead of a file copy."""
    stop = threading.Event()

    def writer():
        connection = sqlite3.connect(database, timeout=10)
        while not stop.is_set():
            connection.execute("insert into articles (title) values ('churn')")
            connection.commit()
        connection.close()

    thread = threading.Thread(target=writer, daemon=True)
    thread.start()
    try:
        target = tmp_path / "under-load.db"
        create_sqlite_backup(database, target)
    finally:
        stop.set()
        thread.join(timeout=5)

    assert verify_backup(target, full=True)["integrity"] == "ok"
    assert backup_status(verify_backup(target, full=True)) == "ok"


def test_a_missing_source_is_an_error_not_an_empty_file(database, tmp_path):
    with pytest.raises(BackupError):
        create_sqlite_backup(tmp_path / "nope.db", tmp_path / "out.db")

    assert not (tmp_path / "out.db").exists()


def test_a_good_backup_verifies(database, tmp_path):
    target = tmp_path / "good.db"
    create_sqlite_backup(database, target)

    result = verify_backup(target, full=True)

    assert result["readable"] and result["schema_ok"]
    assert result["integrity"] == "ok"
    assert result["counts"]["articles"] == 25
    assert backup_status(result) == "ok"


def test_a_truncated_file_does_not_pass(database, tmp_path):
    """The failure the size-and-timestamp listing could never see."""
    target = tmp_path / "truncated.db"
    create_sqlite_backup(database, target)
    data = target.read_bytes()
    target.write_bytes(data[: len(data) // 3])

    result = verify_backup(target, full=True)

    assert backup_status(result) != "ok"
    assert "not" in restorable_summary(result).lower() or "damaged" in restorable_summary(result)


def test_a_file_that_is_not_a_database_is_reported_clearly(tmp_path):
    target = tmp_path / "notadb.db"
    target.write_text("this is not a database at all")

    result = verify_backup(target)

    assert backup_status(result) == "unreadable"
    assert result["error"]


def test_a_database_with_the_wrong_schema_is_not_a_restore(tmp_path):
    target = tmp_path / "other.db"
    connection = sqlite3.connect(target)
    connection.execute("create table unrelated (id integer primary key)")
    connection.commit()
    connection.close()

    result = verify_backup(target)

    assert backup_status(result) == "wrong_schema"
    assert "articles" in result["missing_tables"]
    assert "not a usable restore" in restorable_summary(result)


def test_an_empty_but_valid_database_is_called_empty(tmp_path):
    """Right shape, no content. It would restore, and restore nothing."""
    target = tmp_path / "empty.db"
    connection = sqlite3.connect(target)
    connection.executescript(SCHEMA)
    connection.commit()
    connection.close()

    result = verify_backup(target, full=True)

    assert backup_status(result) == "empty"
    assert "holds no articles" in restorable_summary(result)


def test_a_missing_file_is_reported_rather_than_raising(tmp_path):
    result = verify_backup(tmp_path / "gone.db")

    assert result["readable"] is False
    assert backup_status(result) == "unreadable"


def test_the_summary_names_what_is_inside(database, tmp_path):
    target = tmp_path / "good.db"
    create_sqlite_backup(database, target)

    summary = restorable_summary(verify_backup(target, full=True))

    assert "25 articles" in summary
    assert "integrity checked" in summary


def test_a_quick_check_says_it_did_not_run_the_full_one(database, tmp_path):
    target = tmp_path / "good.db"
    create_sqlite_backup(database, target)

    result = verify_backup(target)

    assert result["integrity"] == "not_checked"
    assert "not integrity checked" in restorable_summary(result)
    # Still usable: the cheap check is what the listing can afford.
    assert backup_status(result) == "ok"


def test_the_newest_restorable_backup_is_found(database, tmp_path):
    good = verify_backup_for(database, tmp_path, "good.db", full=True)
    broken = {"filename": "broken.db", "readable": False, "error": "x"}

    assert latest_verified([broken, good])["filename"] == "good.db"
    assert latest_verified([broken]) is None


def test_an_empty_backup_still_counts_as_restorable(tmp_path):
    """It restores nothing, which the row says. Calling it broken would
    tell a fresh install it has no usable backup."""
    target = tmp_path / "empty.db"
    connection = sqlite3.connect(target)
    connection.executescript(SCHEMA)
    connection.commit()
    connection.close()

    assert latest_verified([verify_backup(target)])["filename"] == "empty.db"


def verify_backup_for(database, tmp_path, name, full=False):
    target = tmp_path / name
    create_sqlite_backup(database, target)
    return verify_backup(target, full=full)


class TestThroughTheEndpoints:
    """Creating a backup should mean something was written that opens."""

    @pytest.fixture(scope="class")
    def api(self, tmp_path_factory):
        from fastapi.testclient import TestClient
        from config import settings
        from src.api import main

        db_dir = tmp_path_factory.mktemp("db")
        original_url = settings.database_url
        # _backup_dir() is absolute, under the project's data directory,
        # so without this the suite writes real backup files into the
        # developer's working copy every time it runs.
        original_dir = main._backup_dir
        backup_dir = tmp_path_factory.mktemp("backups")
        main._backup_dir = lambda: backup_dir
        settings.database_url = f"sqlite:///{db_dir / 'backup_api.db'}"
        try:
            with TestClient(main.app) as client:
                yield client
        finally:
            settings.database_url = original_url
            main._backup_dir = original_dir

    @pytest.fixture(scope="class")
    def staff(self, api):
        from src.api import main
        from src.models.database import User, UserRole

        session = main.SessionFactory()
        try:
            session.add(User(
                email="ops@example.com", name="Ops",
                password_hash=main._hash_password("Str0ng-Passw0rd!"),
                role=UserRole.ADMIN,
            ))
            session.commit()
        finally:
            session.close()
        login = api.post("/api/v1/auth/login", json={
            "email": "ops@example.com", "password": "Str0ng-Passw0rd!",
        })
        assert login.status_code == 200, login.text
        return login.json()["access_token"]

    @pytest.fixture
    def headers(self, staff):
        return {"Authorization": f"Bearer {staff}"}

    def test_creating_a_backup_reads_it_back(self, api, headers):
        response = api.post("/api/v1/admin/backups/create", headers=headers)

        assert response.status_code == 200, response.text
        body = response.json()
        assert body["verified_status"] in {"ok", "empty"}
        assert body["verification"]["integrity"] == "ok"
        assert body["restorable"]

    def test_the_listing_reports_whether_each_file_would_restore(self, api, headers):
        api.post("/api/v1/admin/backups/create", headers=headers)
        body = api.get("/api/v1/admin/backups", headers=headers).json()

        assert body["backups"], body
        assert "verified_status" in body["backups"][0]
        assert "restorable" in body["backups"][0]

    def test_the_drill_runs_the_full_check(self, api, headers):
        created = api.post("/api/v1/admin/backups/create", headers=headers).json()
        response = api.post(
            f"/api/v1/admin/backups/verify?filename={created['filename']}",
            headers=headers,
        )

        assert response.status_code == 200, response.text
        body = response.json()
        assert body["verification"]["integrity"] == "ok"
        assert "does not prove a restore into production" in body["note"]

    def test_a_corrupt_backup_is_reported_by_the_listing(self, api, headers):
        from config import settings
        from src.api import main

        created = api.post("/api/v1/admin/backups/create", headers=headers).json()
        path = Path(created["path"])
        path.write_bytes(path.read_bytes()[:200])

        body = api.get("/api/v1/admin/backups", headers=headers).json()
        row = [item for item in body["backups"] if item["filename"] == created["filename"]][0]

        assert row["verified_status"] != "ok"

    def test_the_listing_names_the_newest_file_that_would_actually_restore(self, api, headers):
        """"Latest" is the newest file; an operator needs the newest one
        that works, which after a corrupt backup is not the same thing."""
        body = api.get("/api/v1/admin/backups", headers=headers).json()

        assert body["latest_restorable"] is not None
        # An empty database still restores; it restores nothing, which
        # the row says. Only unreadable or corrupt files are skipped.
        assert body["latest_restorable"]["verified_status"] in {"ok", "empty"}
        assert body["latest_restorable"]["filename"] != body["backups"][0]["filename"] or \
            body["backups"][0]["verified_status"] in {"ok", "empty"}

    def test_verifying_an_unknown_file_is_a_404(self, api, headers):
        assert api.post(
            "/api/v1/admin/backups/verify?filename=nope.db", headers=headers
        ).status_code == 404

    def test_a_traversal_filename_cannot_reach_outside_the_backup_directory(self, api, headers):
        response = api.post(
            "/api/v1/admin/backups/verify?filename=../../etc/hosts", headers=headers
        )

        assert response.status_code == 404

    def test_the_drill_needs_an_admin(self, api):
        assert api.post(
            "/api/v1/admin/backups/verify?filename=x.db"
        ).status_code in (401, 403)


def test_two_backups_in_the_same_second_do_not_collide(database, tmp_path, monkeypatch):
    """The filename stamp is second-resolution, so a quick second backup
    was overwriting the first -- replacing a known-good file with one
    still being written."""
    import datetime as dt

    from config import settings
    from src.api import main

    monkeypatch.setattr(settings, "database_url", f"sqlite:///{database}")
    monkeypatch.setattr(main, "_backup_dir", lambda: tmp_path / "backups")
    frozen = dt.datetime(2026, 10, 30, 12, 0, 0)
    monkeypatch.setattr(main, "utc_now", lambda: frozen)

    first = main.create_backup(_=None)
    second = main.create_backup(_=None)

    assert first["filename"] != second["filename"]
    assert Path(first["path"]).exists() and Path(second["path"]).exists()


class TestItRefusesToWriteADumpThatCannotBeRestored:
    """`pg_dump` from one major version writes a prologue the next
    one down has never heard of. On 4 December 2026 the api image
    carried client 17 (Debian 13's default) against this compose
    file's server 16, and the restore died on

        unrecognized configuration parameter "transaction_timeout"

    The backup had reported success. That order -- works now, fails
    when you need it -- is the whole reason this project restores its
    backups instead of counting them.
    """

    @staticmethod
    def _module():
        import importlib.util
        from pathlib import Path as _P
        root = _P(__file__).resolve().parent.parent
        spec = importlib.util.spec_from_file_location(
            "backup_database_script", root / "scripts" / "backup_database.py"
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    @pytest.mark.parametrize("banner,expected", [
        ("pg_dump (PostgreSQL) 17.12 (Debian 17.12-0+deb13u1)", 17),
        ("pg_dump (PostgreSQL) 16.16 (Debian 16.16-1.pgdg13+1)", 16),
        ("psql (PostgreSQL) 16.16", 16),
        ("16.16", 16),
        ("18beta1", 18),
    ])
    def test_it_reads_the_major_version(self, banner, expected):
        assert self._module().major_version(banner) == expected

    def test_the_distribution_suffix_is_not_mistaken_for_the_version(self):
        """`(Debian 17.12-0+deb13u1)` holds digits too. A parser that
        took the last number would answer 13."""
        assert self._module().major_version(
            "pg_dump (PostgreSQL) 16.16 (Debian 16.16-1.pgdg13+1)"
        ) == 16

    @pytest.mark.parametrize("junk", ["", "garbage", None])
    def test_unreadable_versions_are_none_not_a_guess(self, junk):
        """None means "could not tell" and the caller proceeds. A
        wrong integer would mean refusing a good backup, or allowing a
        bad one."""
        assert self._module().major_version(junk) is None

    def test_a_banner_ending_in_a_bracket_still_parses(self):
        """The first version of this helper took everything after the
        last `)`, which for pg_dump's own banner is the empty string.
        It returned None, so the check passed silently and protected
        nothing -- a version check that cannot read a version is the
        exact failure it exists to stop."""
        module = self._module()
        banner = "pg_dump (PostgreSQL) 17.12 (Debian 17.12-0+deb13u1)"
        assert banner.endswith(")")
        assert module.major_version(banner) == 17
