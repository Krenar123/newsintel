# -*- coding: utf-8 -*-
"""The deployment description, checked without a server.

None of this can prove the stack comes up -- that needs Docker, which
is not on the development machine, so the first real test is the
first deploy. What it can do is catch the things that are true or
false by reading, and every one of these was wrong on 1 December
2026 before it was looked at.

The worst was not a container: `.env.production` was **not
gitignored**, and the repository is public. The file holds the
database password, the admin password and the AI key. `.gitignore`
had `.env` and nothing else.
"""

import os
import re
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent


def compose(name: str) -> dict:
    return yaml.safe_load((ROOT / name).read_text(encoding="utf-8"))


def _caddy_ports() -> set:
    caddy = compose("docker-compose.caddy.yml")["services"]["caddy"]
    return {mapping.split(":")[0] for mapping in caddy["ports"]}


def _template_values() -> dict:
    values = {}
    for line in (ROOT / ".env.production.example").read_text(
            encoding="utf-8").splitlines():
        if line.strip() and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            values[key] = value.strip()
    return values


def _split_mapping(mapping: str) -> list:
    """Split a compose port mapping on its real separators.

    `${FRONTEND_PUBLIC_PORT:-8080}` contains a colon, so a plain
    `.split(":")` cuts the variable in half and hands back `-8080}`
    as if it were the host port. The guard below compared that to
    "80", which it is never equal to, so it passed on every input it
    was ever given -- including the one it existed to reject.
    """
    parts, depth, current = [], 0, ""
    for character in mapping:
        if character == "{":
            depth += 1
        elif character == "}":
            depth -= 1
        if character == ":" and depth == 0:
            parts.append(current)
            current = ""
        else:
            current += character
    parts.append(current)
    return parts


def _resolve(fragment: str, env: dict) -> str:
    """Expand one `${NAME:-default}` the way compose would."""
    match = re.fullmatch(r"\$\{([A-Z_]+)(?::-([^}]*))?\}", fragment.strip())
    if not match:
        return fragment.strip()
    name, default = match.group(1), match.group(2) or ""
    return env.get(name) or default


def _host_port(mapping: str, env: dict) -> str:
    """The port on the host, which is the one that can collide."""
    parts = _split_mapping(mapping)
    return _resolve(parts[-2], env) if len(parts) >= 2 else ""


def _run_generator(path: Path) -> None:
    """Produce a real .env.production somewhere harmless.

    Never into the repository: the generator overwrites, and the file
    it overwrites holds a live deployment's database password.
    """
    import subprocess
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "make_production_env.py"),
         "--app-host", "app.example.invalid",
         "--api-host", "api.example.invalid",
         "--email", "owner@example.invalid",
         "--output", str(path), "--force"],
        cwd=ROOT, capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def _generated_env(tmp_path: Path) -> dict:
    path = tmp_path / ".env.production"
    _run_generator(path)
    values = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip() and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            values[key] = value
    return values


class TestSecretsCannotBeCommitted:
    """`git check-ignore` skips anything already in the index.

    That is the opposite of what a guard here wants. Without
    `--no-index`, "is `.env.production` ignored?" answers *yes, it is
    not ignored but it is tracked* -- so the test would fall silent
    at the exact moment somebody committed one. Measured 1 December
    2026 while mutation-testing this file: commenting out the
    negation that keeps `.env.example` tracked changed nothing,
    because the file is in the index.
    """

    @staticmethod
    def _ignored(name: str) -> bool:
        import subprocess
        return subprocess.run(
            ["git", "check-ignore", "-q", "--no-index", name],
            cwd=ROOT, capture_output=True,
        ).returncode == 0

    @staticmethod
    def _tracked(name: str) -> bool:
        import subprocess
        out = subprocess.run(
            ["git", "ls-files", "--error-unmatch", name],
            cwd=ROOT, capture_output=True,
        )
        return out.returncode == 0

    @pytest.mark.parametrize("name", [
        ".env.production", ".env.local", ".env.staging", ".env.production.local",
    ])
    def test_an_env_file_is_ignored(self, name):
        assert self._ignored(name), (
            f"{name} would be committed. The repository is public and that "
            "file holds the database and admin passwords."
        )

    @pytest.mark.parametrize("name", [".env.production", ".env.local"])
    def test_no_env_file_is_already_committed(self, name):
        """The ignore rule is no help for a file that is already in.
        This is the question the rule cannot answer."""
        assert not self._tracked(name), (
            f"{name} is committed to a public repository. Rotate every "
            "secret in it, then remove it from the history."
        )

    @pytest.mark.parametrize("name", [".env.example", ".env.production.example"])
    def test_the_templates_are_still_tracked(self, name):
        """Ignoring `.env.*` must not swallow the templates."""
        assert not self._ignored(name), f"{name} is ignored and should not be"
        assert self._tracked(name), f"{name} is not in the repository"

    def test_the_template_carries_no_real_secret(self):
        text = (ROOT / ".env.production.example").read_text(encoding="utf-8")
        for line in text.splitlines():
            if line.startswith(("AI_API_KEY=", "ANTHROPIC_API_KEY=",
                                "FACEBOOK_ACCESS_TOKEN=", "SMTP_PASSWORD=")):
                assert line.split("=", 1)[1].strip() == "", (
                    f"a real value is sitting in the template: {line.split('=')[0]}"
                )


class TestNothingIsExposedWithoutTLS:
    """Published on 0.0.0.0, the API answered plain HTTP on the public
    address, so a token sent to the bare IP travelled in clear while
    TLS sat in front of it unused."""

    @pytest.mark.parametrize("service", ["api", "frontend"])
    def test_the_service_binds_the_loopback_by_default(self, service):
        ports = compose("docker-compose.production.yml")["services"][service]["ports"]
        assert ports, f"{service} publishes nothing at all"
        for mapping in ports:
            assert mapping.startswith("${"), mapping
            default = re.match(r"\$\{[A-Z_]+:-([^}]+)\}", mapping)
            assert default and default.group(1) == "127.0.0.1", (
                f"{service} publishes on {mapping}, reachable from outside "
                "the host without TLS"
            )

    def test_the_database_is_not_published_at_all(self):
        db = compose("docker-compose.production.yml")["services"]["db"]
        assert "ports" not in db, (
            "PostgreSQL is reachable from the internet"
        )

    def test_nothing_else_wants_a_port_caddy_holds(self):
        """Caddy needs 80 for the ACME challenge and 443 for TLS, and
        two containers cannot hold one port -- the overlay simply
        would not start.

        Both ports, not just 80: the mutation that moved the API's
        default to 443 went unnoticed by a check that only knew
        about one of them.
        """
        caddy = compose("docker-compose.caddy.yml")["services"]["caddy"]
        held = {mapping.split(":")[0] for mapping in caddy["ports"]}
        base = compose("docker-compose.production.yml")["services"]
        for name, service in base.items():
            for mapping in service.get("ports", []):
                assert _host_port(mapping, {}) not in held, (
                    f"{name} takes host port {_host_port(mapping, {})}, "
                    f"which Caddy holds"
                )

    def test_nothing_else_wants_port_80_once_the_template_is_applied(self):
        """The compose defaults were never the problem.

        The test above reads `${FRONTEND_PUBLIC_PORT:-8080}` and sees
        8080, which is the value nobody uses: the runbook says to
        copy `.env.production.example`, and that file set
        FRONTEND_PUBLIC_PORT=80. So the documented deployment put the
        dashboard and Caddy on the same host port, and the overlay
        that was supposed to provide TLS could not bind. A guard that
        checks a default while an env file overrides it is checking
        the wrong number.
        """
        template = _template_values()
        base = compose("docker-compose.production.yml")["services"]
        for name, service in base.items():
            for mapping in service.get("ports", []):
                host = _host_port(mapping, template)
                assert host not in _caddy_ports(), (
                    f"{name} takes host port {host} once "
                    f".env.production.example is applied; Caddy needs it"
                )


class TestTheTLSOverlayIsCoherent:
    def test_caddy_holds_both_public_ports(self):
        caddy = compose("docker-compose.caddy.yml")["services"]["caddy"]
        assert set(caddy["ports"]) == {"80:80", "443:443"}

    def test_the_overlay_needs_no_unparseable_tag(self):
        """`!override` needs Compose 2.20+ and cannot be read by
        anything else, including this test.

        Comments are stripped first. The file explains in a comment
        why it no longer uses the tag, and the first version of this
        guard read that explanation and failed -- the same mistake as
        a guard that finds a word in a code comment and calls the
        page compliant.
        """
        text = (ROOT / "docker-compose.caddy.yml").read_text(encoding="utf-8")
        code = re.sub(r"^\s*#.*$", "", text, flags=re.MULTILINE)
        assert "!override" not in code
        assert "!reset" not in code
        # And it must still parse with a plain YAML reader, which is
        # the property the tag took away.
        yaml.safe_load(text)

    def test_every_variable_caddy_reads_is_one_the_generator_writes(self, tmp_path):
        """The Caddyfile is substituted at runtime, so a name that
        nothing sets becomes an empty hostname and Caddy answers
        every request with a certificate error.

        This used to read the generator's *source* with two regexes
        looking for assignment-shaped text. Moving those three names
        from an appended f-string into the replacement table -- which
        changed nothing about the file produced -- broke the guard,
        which is the tell that it was never checking the file. It
        runs the generator now and reads the result.
        """
        caddyfile = (ROOT / "deploy" / "Caddyfile").read_text(encoding="utf-8")
        used = set(re.findall(r"\{\$([A-Z_]+)\}", caddyfile))
        written = _generated_env(tmp_path)
        missing = {name for name in used if not written.get(name)}
        assert not missing, (
            f"the Caddyfile reads {sorted(missing)} and the generator "
            "leaves them empty or absent"
        )
        # Present is not enough: the template ships placeholder
        # hostnames, so a generator that stopped substituting would
        # leave `app.yourdomain.com` in place and still satisfy a
        # check that only asks whether the key has a value.
        assert written["APP_HOST"] == "app.example.invalid"
        assert written["API_HOST"] == "api.example.invalid"
        assert written["TLS_EMAIL"] == "owner@example.invalid"

    def test_the_generator_fills_the_hostnames_in_rather_than_appending(
            self, tmp_path):
        """A second APP_HOST line is a coin toss over which hostname
        Caddy asks a certificate authority for."""
        path = tmp_path / ".env.production"
        _run_generator(path)
        keys = [line.split("=", 1)[0]
                for line in path.read_text(encoding="utf-8").splitlines()
                if line.strip() and not line.startswith("#") and "=" in line]
        duplicates = sorted({key for key in keys if keys.count(key) > 1})
        assert not duplicates, f"written twice: {duplicates}"

    def test_caddy_is_passed_what_the_caddyfile_reads(self):
        caddyfile = (ROOT / "deploy" / "Caddyfile").read_text(encoding="utf-8")
        used = set(re.findall(r"\{\$([A-Z_]+)\}", caddyfile))
        env = compose("docker-compose.caddy.yml")["services"]["caddy"]["environment"]
        assert used <= set(env), f"not passed into the container: {used - set(env)}"


class TestTheFrontendCheckActuallyChecks:
    """`npx tsc --noEmit` in `frontend/` compiles nothing.

    `tsconfig.json` there is a solution file -- `"files": []` and two
    references -- so a bare `tsc` has no inputs, exits zero, and
    reports nothing. It was used as "the typecheck" repeatedly on
    2 December 2026 and passed over duplicate type declarations and
    half a dozen real errors that `tsc -b` then found. A check that
    cannot fail is worse than no check: it is a reason not to run
    the real one.

    The real one is `npm run build`, which is `tsc -b && vite build`,
    and the release gate runs it.
    """

    def test_a_bare_typecheck_has_no_inputs(self):
        import json
        config = json.loads(
            (ROOT / "frontend" / "tsconfig.json").read_text(encoding="utf-8")
        )
        assert config.get("files") == [] and "include" not in config, (
            "frontend/tsconfig.json now has inputs of its own. If a bare "
            "`tsc --noEmit` checks the app, say so and delete this test; "
            "until then it does not."
        )

    def test_the_build_script_is_the_project_build(self):
        import json
        package = json.loads(
            (ROOT / "frontend" / "package.json").read_text(encoding="utf-8")
        )
        assert package["scripts"]["build"].startswith("tsc -b"), (
            "the only command that typechecks the app is the build"
        )

    def test_the_release_gate_runs_it(self):
        gate = (ROOT / "scripts" / "release_gate.py").read_text(encoding="utf-8")
        assert "build" in gate and "npm" in gate


class TestTheRunbookMatchesTheFiles:
    def test_it_names_the_overlay(self):
        runbook = (ROOT / "docs" / "DEPLOY_VPS.md").read_text(encoding="utf-8")
        assert "docker-compose.caddy.yml" in runbook

    def test_every_command_block_is_posix(self):
        """The older runbook is PowerShell throughout, which is what
        it was written on and not what it is being run from.

        This reads the fenced command blocks, not the prose: the page
        is allowed to *mention* PowerShell when explaining what it
        replaced, and the first version of this guard banned the word
        and failed on that sentence.
        """
        runbook = (ROOT / "docs" / "DEPLOY_VPS.md").read_text(encoding="utf-8")
        blocks = re.findall(r"```bash\n(.*?)```", runbook, re.DOTALL)
        assert blocks, "the runbook has no command blocks at all"
        for block in blocks:
            assert "\\venv\\Scripts" not in block, block
            assert "$env:" not in block, block
            assert not re.search(r"^\s*\$[A-Za-z]", block, re.MULTILINE), block

    def test_it_says_a_hostname_change_needs_a_rebuild(self):
        """`VITE_API_BASE_URL` is a build arg, so it is baked into the
        bundle. Moving to a real domain and only restarting leaves the
        dashboard calling the old host, which presents as CORS."""
        runbook = (ROOT / "docs" / "DEPLOY_VPS.md").read_text(encoding="utf-8")
        assert "--build -d frontend" in runbook

    def test_the_frontend_really_does_take_it_at_build_time(self):
        """If this ever becomes a runtime variable the warning above
        turns into a lie, which is worse than no warning."""
        dockerfile = (ROOT / "Dockerfile.frontend").read_text(encoding="utf-8")
        assert "ARG VITE_API_BASE_URL" in dockerfile
        build = compose("docker-compose.production.yml")["services"]["frontend"]["build"]
        assert "VITE_API_BASE_URL" in build.get("args", {})

    def _apt_installs(self):
        """Every package named on an `apt install` line in a command
        block. Reads the command the reader will paste, not the prose
        around it: a page that merely discusses a package name is
        fine, a page that tells you to install it is not."""
        runbook = (ROOT / "docs" / "DEPLOY_VPS.md").read_text(encoding="utf-8")
        packages = set()
        for block in re.findall(r"```bash\n(.*?)```", runbook, re.DOTALL):
            for line in block.splitlines():
                match = re.search(r"\bapt(?:-get)?\s+install\s+(.*)", line)
                if not match:
                    continue
                for word in match.group(1).split():
                    if not word.startswith("-"):
                        packages.add(word)
        assert packages, "the runbook installs nothing at all"
        return packages

    def test_it_installs_docker_under_the_name_ubuntu_actually_has(self):
        """`docker-compose-plugin` is the name in Docker's own apt
        repository at download.docker.com. Ubuntu's archive does not
        carry it, and this file said it until 4 December 2026 -- so
        the very first command on a fresh server died with `Unable to
        locate package`, before anything had been built.

        Checked against packages.ubuntu.com for noble on that date:
        docker.io 29.1.3 (amd64), docker-compose-v2 2.24.6,
        docker-buildx 0.20.1, all in universe.
        """
        packages = self._apt_installs()
        assert "docker-compose-plugin" not in packages, (
            "that package exists only in Docker's own repository, "
            "which these instructions never add"
        )
        assert "docker-compose-v2" in packages, (
            "nothing would provide `docker compose`, which every "
            "command from section 4 onwards begins with"
        )

    def test_it_installs_buildx_because_compose_builds_through_it(self):
        """`docker.io` only *suggests* buildx, so apt does not pull it
        in. Compose v2 builds through BuildKit and the runbook's own
        bring-up line is `up --build`."""
        runbook = (ROOT / "docs" / "DEPLOY_VPS.md").read_text(encoding="utf-8")
        assert "up --build" in runbook, "this guard is anchored to nothing"
        assert "docker-buildx" in self._apt_installs()

    def test_it_says_to_restore_a_backup_before_needing_one(self):
        runbook = (ROOT / "docs" / "DEPLOY_VPS.md").read_text(encoding="utf-8")
        body = re.sub(r"^\s*#.*$", "", runbook, flags=re.MULTILINE)
        assert "Restore it once" in body


class TestTheBackupCommandCanActuallyRun:
    """`CLOUD_DEPLOYMENT_RUNBOOK.md` says to take a backup inside the
    api container before a risky operation. On 4 December 2026 that
    was impossible: the image had no pg_dump, so the script printed
    the command it would have run and exited 1. A backup step that
    silently does nothing is worse than no backup step, because you
    proceed believing you have one."""

    def _installed_packages(self):
        """Packages named on the Dockerfile's apt-get install, with
        line continuations joined and comments stripped.

        The first version of this guard searched the whole file for
        the string. It passed with the package deleted, because the
        comment explaining why the package is there also contains the
        word -- the guard was reading the justification instead of the
        instruction."""
        text = (ROOT / "Dockerfile").read_text(encoding="utf-8")
        text = re.sub(r"^\s*#.*$", "", text, flags=re.MULTILINE)
        text = text.replace("\\\n", " ")
        packages = set()
        for line in text.splitlines():
            match = re.search(r"apt-get\s+install\s+(.*)", line)
            if not match:
                continue
            for word in match.group(1).split():
                if word.startswith("-") or word in {"&&", "rm", "-rf"}:
                    continue
                if word.startswith("/"):
                    break
                packages.add(word)
        assert packages, "the Dockerfile installs nothing at all"
        return packages

    def _pinned_client_major(self):
        """The PG_MAJOR the Dockerfile installs the client for."""
        text = (ROOT / "Dockerfile").read_text(encoding="utf-8")
        match = re.search(r"^ARG\s+PG_MAJOR=(\d+)\s*$", text, re.MULTILINE)
        assert match, "the Dockerfile no longer pins a client version"
        assert "postgresql-client-${PG_MAJOR}" in text, (
            "PG_MAJOR is declared but the install does not use it"
        )
        return int(match.group(1))

    def _server_major(self):
        """The major version of the db image compose actually runs."""
        image = compose("docker-compose.production.yml")["services"]["db"]["image"]
        match = re.search(r":(\d+)", image)
        assert match, f"cannot read a major version out of {image!r}"
        return int(match.group(1))

    def test_the_api_image_has_pg_dump(self):
        assert self._pinned_client_major(), (
            "scripts/backup_database.py shells out to pg_dump and "
            "scripts/restore_database.py to pg_restore"
        )

    def test_the_client_matches_the_server_it_will_dump(self):
        """Debian 13 ships client 17; this compose file runs server
        16. A pg_dump 17 dump sets `transaction_timeout` in its
        prologue and PostgreSQL 16 rejects it, so the backup succeeds
        and the restore fails. Measured on the live deployment on
        4 December 2026, by restoring one."""
        assert self._pinned_client_major() == self._server_major(), (
            "the api image would write dumps this server cannot restore"
        )

    def test_the_runbook_still_tells_you_to_use_it(self):
        """Anchors the guard above: if that instruction is ever
        dropped, this test should be reconsidered rather than quietly
        protecting a package nothing needs."""
        runbook = (ROOT / "docs" / "CLOUD_DEPLOYMENT_RUNBOOK.md").read_text(encoding="utf-8")
        assert "backup_database.py" in runbook


class TestTheReleaseGateCoversTheProductionDialect:
    """`pytest -q` runs on SQLite. Every test of the PostgreSQL path
    skips without NEWSINTEL_TEST_POSTGRES, so the gate reported green
    while the production dialect had no coverage at all -- which is
    how a `String(500)` column received 503 characters, in a suite of
    2340 passing tests, and stalled the live deployment at 1.4% of
    its corpus processed."""

    def test_the_gate_refuses_sqlite_only_coverage(self):
        gate = (ROOT / "scripts" / "release_gate.py").read_text(encoding="utf-8")
        assert "NEWSINTEL_TEST_POSTGRES" in gate, (
            "the gate does not mention the variable the dialect tests need"
        )
        assert "--skip-postgres" in gate, (
            "opting out of production-dialect coverage must be explicit"
        )

    def test_the_tests_it_is_protecting_still_use_that_variable(self):
        """Anchors the guard above to the thing it guards. If the
        dialect tests stop reading this variable, the gate's check
        becomes decoration."""
        users = [
            path.name
            for path in (ROOT / "tests").glob("test_*.py")
            if "NEWSINTEL_TEST_POSTGRES" in path.read_text(encoding="utf-8")
        ]
        assert len(users) >= 2, f"only {users} read it"
