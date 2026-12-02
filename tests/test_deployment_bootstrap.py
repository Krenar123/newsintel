# -*- coding: utf-8 -*-
"""The deployment must seed itself, and say so when it has not.

A first deployment on 2 December 2026 came up correct and unusable:
42 tables, no administrator, no sources. Nothing in the compose file
ran the seeding step, the runbook did not mention it, and
`validate_env.py --strict --check-db` -- the verification step the
runbook does name -- reported the deployment healthy.

These guard the wiring that fixes it: a one-shot container nothing
can start without, and a verification step that looks for the two
absences that leave a stack running and useless.
"""

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent


def compose(name: str) -> dict:
    return yaml.safe_load((ROOT / name).read_text(encoding="utf-8"))


class TestNothingServesTrafficBeforeTheDatabaseIsUsable:
    def test_the_stack_has_a_bootstrap_step(self):
        assert "bootstrap" in compose("docker-compose.production.yml")["services"]

    def test_it_runs_the_bootstrap_script(self):
        service = compose("docker-compose.production.yml")["services"]["bootstrap"]
        assert "scripts/bootstrap.py" in service["command"]

    def test_it_is_one_shot(self):
        service = compose("docker-compose.production.yml")["services"]["bootstrap"]
        assert str(service.get("restart")) == "no", (
            "A seeding step that restarts on exit is a loop, not a step.")

    @pytest.mark.parametrize("service", ["api", "scheduler"])
    def test_it_must_succeed_before_the_service_starts(self, service):
        depends = compose("docker-compose.production.yml")["services"][service]["depends_on"]
        assert depends.get("bootstrap", {}).get("condition") == \
            "service_completed_successfully", (
            f"{service} can start over a database with no administrator "
            "and no sources, which is the state this exists to prevent.")

    def test_it_is_given_the_credentials_it_seeds(self):
        env = compose("docker-compose.production.yml")["services"]["bootstrap"]["environment"]
        for name in ("DATABASE_URL", "SEED_ADMIN_EMAIL", "SEED_ADMIN_PASSWORD"):
            assert name in env, f"the bootstrap cannot see {name}"

    def test_it_waits_for_the_database(self):
        depends = compose("docker-compose.production.yml")["services"]["bootstrap"]["depends_on"]
        assert depends["db"]["condition"] == "service_healthy"


class TestTheSchedulerEmailSwitchIsABoolean:
    """`${VAR:+--no-email}` expands for any non-empty value.

    So `SCHEDULER_NO_EMAIL=false`, written by somebody turning email
    on, switched it off exactly as firmly as `true` did, and the only
    symptom was mail that never arrived.
    """

    def test_compose_no_longer_passes_the_flag_by_presence(self):
        text = (ROOT / "docker-compose.production.yml").read_text(encoding="utf-8")
        code = re.sub(r"^\s*#.*$", "", text, flags=re.MULTILINE)
        assert ":+" not in code, (
            "a `:+` expansion treats any value, including 'false', as on")

    def test_the_scheduler_reads_it_itself(self):
        env = compose("docker-compose.production.yml")["services"]["scheduler"]["environment"]
        assert "SCHEDULER_NO_EMAIL" in env

    @pytest.mark.parametrize("value,expected", [
        ("true", True), ("True", True), ("yes", True), ("on", True), ("1", True),
        ("false", False), ("False", False), ("no", False), ("0", False), ("", False),
    ])
    def test_the_value_decides(self, value, expected, monkeypatch):
        module = _load_scheduler()
        monkeypatch.setenv("SCHEDULER_NO_EMAIL", value)
        assert module._no_email_from_env() is expected


def _load_scheduler():
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "_scheduler_under_test", ROOT / "scripts" / "scheduler.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestOnePasswordImplementation:
    """Four copies agreed by luck, not by construction.

    A script that writes a hash the API cannot verify produces an
    account that rejects the right password, with nothing raised
    anywhere -- indistinguishable from a typo, on a password nobody
    typed.
    """

    def test_only_one_file_implements_it(self):
        hits = subprocess.run(
            ["grep", "-rl", "pbkdf2_hmac", "--include=*.py",
             "src", "scripts", "config"],
            cwd=ROOT, capture_output=True, text=True).stdout.split()
        assert hits == ["src/api/passwords.py"], hits

    def test_nothing_else_defines_one(self):
        hits = subprocess.run(
            ["grep", "-rln", "def hash_password", "--include=*.py",
             "src", "scripts", "config"],
            cwd=ROOT, capture_output=True, text=True).stdout.split()
        assert hits == ["src/api/passwords.py"], hits

    @pytest.mark.parametrize("script", [
        "scripts/seed_demo_users.py", "scripts/create_pilot_client.py",
    ])
    def test_the_scripts_that_hash_import_it(self, script):
        assert "from src.api.passwords import hash_password" in \
            (ROOT / script).read_text(encoding="utf-8")

    def test_setup_db_seeds_through_the_shared_module(self):
        """It stopped hashing at all: the one copy of "create the
        administrator" is the one the deployment runs."""
        text = (ROOT / "scripts" / "setup_db.py").read_text(encoding="utf-8")
        assert "from src.operations.first_run import" in text
        assert "ensure_admin_user" in text and "ensure_sources" in text

    def test_the_api_verifies_what_the_shared_module_writes(self):
        from src.api.passwords import hash_password, verify_password
        assert verify_password("x", hash_password("x")) is True

    def test_raising_the_iteration_count_would_not_lock_anyone_out(self):
        """The count is read back out of the stored hash."""
        from src.api import passwords
        old = f"pbkdf2_sha256$1000${'ab' * 16}$" + passwords._digest(
            "x", "ab" * 16, 1000)
        assert passwords.verify_password("x", old) is True
        assert passwords.ITERATIONS != 1000


class TestTheRepairItPrintsCanBeRun:
    """A command that can only fail on the host it is read on.

    `repair_schema.py --apply` refuses on PostgreSQL -- it cannot
    copy a file for a backup -- so printing it bare beside the
    problem is the mistake four admin panels made with hard-coded
    Windows paths. The deployment is PostgreSQL.
    """

    @staticmethod
    def _command(dialect: str) -> str:
        module = _load_bootstrap()

        class _Dialect:
            name = dialect

        class _Engine:
            pass

        engine = _Engine()
        engine.dialect = _Dialect()
        return module.repair_command(engine)

    def test_postgres_is_told_about_the_snapshot_flag(self):
        command = self._command("postgresql")
        assert "--snapshot-taken" in command or "--no-backup" in command

    def test_sqlite_is_not_asked_for_one_it_does_not_need(self):
        assert self._command("sqlite") == \
            "python scripts/repair_schema.py --apply"

    @pytest.mark.parametrize("dialect", ["postgresql", "sqlite"])
    def test_every_flag_it_names_is_one_the_repair_script_accepts(self, dialect):
        """A plausible flag is worse than none: it fails on a typo
        the reader will blame on themselves.

        The first version of this checked that `--snapshot-taken`
        appeared somewhere in repair_schema.py, which stayed true
        when the hint was changed to print `--snapshot-done`. It
        reads the flags out of the command now.
        """
        repair = (ROOT / "scripts" / "repair_schema.py").read_text(encoding="utf-8")
        named = set(re.findall(r"(--[a-z][a-z-]+)", self._command(dialect)))
        assert named, "the hint names no flags at all"
        for flag in named:
            assert f'"{flag}"' in repair, (
                f"the hint tells the operator to pass {flag}, which "
                "repair_schema.py does not accept")


class TestItRefusesToStartOverADriftedSchema:
    """The failure this project has already had once.

    A database stamped eight revisions back, missing the columns
    four shipped features read, with an API happily serving over it.
    Nothing announced it.
    """

    @staticmethod
    def _run(database: Path) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "bootstrap.py")],
            cwd=ROOT, capture_output=True, text=True,
            env={**os.environ,
                 "DATABASE_URL": f"sqlite:///{database}",
                 "SEED_ADMIN_EMAIL": "owner@example.invalid",
                 "SEED_ADMIN_PASSWORD": "a-real-password-here"})

    @staticmethod
    def _drifted(tmp_path: Path) -> Path:
        from sqlalchemy import text as sql
        from src.models.database import get_engine
        from src.operations.first_run import create_and_stamp

        database = tmp_path / "drifted.db"
        engine = get_engine(f"sqlite:///{database}")
        create_and_stamp(engine, ROOT)
        with engine.begin() as connection:
            connection.execute(sql("ALTER TABLE users DROP COLUMN totp_secret"))
        engine.dispose()
        return database

    def test_it_stops(self, tmp_path):
        result = self._run(self._drifted(tmp_path))
        assert result.returncode == 1, result.stdout + result.stderr
        assert "Refusing to continue" in result.stdout

    def test_it_says_what_is_missing(self, tmp_path):
        result = self._run(self._drifted(tmp_path))
        assert "totp_secret" in result.stdout

    def test_it_seeds_nothing_while_it_is_refusing(self, tmp_path):
        """Half a bootstrap over a half-schema is worse than none."""
        database = self._drifted(tmp_path)
        self._run(database)

        from src.models.database import get_engine, get_session_factory, Source
        engine = get_engine(f"sqlite:///{database}")
        session = get_session_factory(engine)()
        try:
            assert session.query(Source).count() == 0
        finally:
            session.close()
            engine.dispose()

    def test_a_current_schema_is_not_refused(self, tmp_path):
        from src.models.database import get_engine
        from src.operations.first_run import create_and_stamp

        database = tmp_path / "current.db"
        engine = get_engine(f"sqlite:///{database}")
        create_and_stamp(engine, ROOT)
        engine.dispose()

        result = self._run(database)
        assert result.returncode == 0, result.stdout + result.stderr
        assert "Ready: 1 administrator(s)" in result.stdout


def _load_bootstrap():
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "_bootstrap_under_test", ROOT / "scripts" / "bootstrap.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestTheVerificationStepLooksForAUsableDeployment:
    def test_it_reports_an_error_with_no_administrator_and_no_sources(
            self, tmp_path):
        """The state a first deployment actually reached."""
        from src.models.database import get_engine
        from src.operations.first_run import create_and_stamp

        database = tmp_path / "empty.db"
        engine = get_engine(f"sqlite:///{database}")
        create_and_stamp(engine, ROOT)
        engine.dispose()

        report = _validate_env(f"sqlite:///{database}")
        assert "No active administrator" in report
        assert "No active sources" in report
        assert "scripts/bootstrap.py" in report, (
            "An error nobody can act on is a warning with a louder word.")

    def test_it_is_quiet_once_the_bootstrap_has_run(self, tmp_path):
        from config import settings
        from src.models.database import get_engine, get_session_factory
        from src.operations.first_run import (
            create_and_stamp, ensure_admin_user, ensure_sources)

        database = tmp_path / "ready.db"
        engine = get_engine(f"sqlite:///{database}")
        create_and_stamp(engine, ROOT)
        session = get_session_factory(engine)()
        ensure_admin_user(session, "owner@example.invalid", "a-real-password")
        ensure_sources(session, settings.countries_dir)
        session.close()
        engine.dispose()

        report = _validate_env(f"sqlite:///{database}")
        assert "No active administrator" not in report
        assert "No active sources" not in report


def _validate_env(database_url: str) -> str:
    environment = {
        **os.environ,
        "APP_ENV": "development",
        "DATABASE_URL": database_url,
        "CORS_ORIGINS": "https://app.example.invalid",
        "SEED_ADMIN_EMAIL": "owner@example.invalid",
        "SEED_ADMIN_PASSWORD": "a-real-password-here",
    }
    return subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "validate_env.py"), "--check-db"],
        cwd=ROOT, capture_output=True, text=True, env=environment,
    ).stdout


class TestTheMergedGraphIsCoherent:
    """The documented command merges both files; neither alone is
    what runs, and a dependency naming a service the overlay renames
    fails at `up` with a message about the wrong thing."""

    @staticmethod
    def _merged() -> dict:
        base = compose("docker-compose.production.yml")["services"]
        overlay = compose("docker-compose.caddy.yml")["services"]
        return {**base, **overlay}

    def test_no_service_depends_on_one_that_does_not_exist(self):
        services = self._merged()
        for name, service in services.items():
            for dependency in (service.get("depends_on") or {}):
                assert dependency in services, (
                    f"{name} waits for {dependency}, which is not a service")

    def test_the_start_order_puts_the_bootstrap_before_everything_it_serves(self):
        services = self._merged()
        order, seen = [], set()

        def visit(name, stack=()):
            assert name not in stack, f"cycle: {' -> '.join(stack + (name,))}"
            if name in seen:
                return
            for dependency in (services[name].get("depends_on") or {}):
                visit(dependency, stack + (name,))
            seen.add(name)
            order.append(name)

        for name in services:
            visit(name)
        assert order.index("db") < order.index("bootstrap")
        for name in ("api", "scheduler"):
            assert order.index("bootstrap") < order.index(name)

    def test_every_variable_with_no_default_is_in_the_template(self):
        """`${X:?...}` aborts `up` with a message naming X, which is
        better than most -- but only if the template has a line to
        fill in."""
        text = "".join(
            (ROOT / name).read_text(encoding="utf-8")
            for name in ("docker-compose.production.yml",
                         "docker-compose.caddy.yml"))
        required = set(re.findall(r"\$\{([A-Z_]+)(?::\?|\})", text))
        template = {
            line.split("=", 1)[0]
            for line in (ROOT / ".env.production.example").read_text(
                encoding="utf-8").splitlines()
            if line.strip() and not line.startswith("#") and "=" in line}
        assert not (required - template), (
            f"compose needs {sorted(required - template)} and the "
            "template offers no line for them")
