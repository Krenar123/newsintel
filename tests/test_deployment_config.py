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
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent


def compose(name: str) -> dict:
    return yaml.safe_load((ROOT / name).read_text(encoding="utf-8"))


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

    def test_nothing_else_wants_port_80(self):
        """Caddy needs 80 for the ACME challenge, and two containers
        cannot hold one port -- the overlay simply would not start."""
        base = compose("docker-compose.production.yml")["services"]
        for name, service in base.items():
            for mapping in service.get("ports", []):
                host = mapping.split(":")[-2]
                assert "80" != host.strip("${}").split(":-")[-1], (
                    f"{name} takes host port 80, which Caddy needs"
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

    def test_every_variable_caddy_reads_is_one_the_generator_writes(self):
        """The Caddyfile is substituted at runtime, so a name that
        nothing sets becomes an empty hostname and Caddy answers
        every request with a certificate error."""
        caddyfile = (ROOT / "deploy" / "Caddyfile").read_text(encoding="utf-8")
        used = set(re.findall(r"\{\$([A-Z_]+)\}", caddyfile))
        generator = (ROOT / "scripts" / "make_production_env.py").read_text(
            encoding="utf-8")
        written = set(re.findall(r"^([A-Z_]+)=\{", generator, re.MULTILINE))
        written |= set(re.findall(r'f"([A-Z_]+)=', generator))
        missing = used - written
        assert not missing, (
            f"the Caddyfile reads {sorted(missing)} and nothing writes them"
        )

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

    def test_it_says_to_restore_a_backup_before_needing_one(self):
        runbook = (ROOT / "docs" / "DEPLOY_VPS.md").read_text(encoding="utf-8")
        body = re.sub(r"^\s*#.*$", "", runbook, flags=re.MULTILINE)
        assert "Restore it once" in body
