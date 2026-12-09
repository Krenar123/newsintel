"""A setting production cannot set is not a setting.

`docker-compose.production.yml` enumerates environment variables rather
than using `env_file`, so a value written into `.env.production` reaches
the containers only if someone also listed it there. Nothing says when
they did not: the container starts, the code reads `settings.x`, gets
the dataclass default, and every health check stays green.

That is how `ENABLE_LLM_NER=true` sat in `.env.production` doing
nothing, and it is how the knobs that bound the extraction bill --
`LLM_NER_MAX_CHARS`, `LLM_NER_MAX_OUTPUT_TOKENS`, `LLM_NER_EFFORT` --
were unreachable on the one deployment that pays for them.

So: every setting the extraction path reads must be passed to every
service that runs it.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
COMPOSE = ROOT / "docker-compose.production.yml"

#: The modules that run inside the api and scheduler containers and
#: read configuration to decide what to send and what it may cost.
#: Every module in the processing package, not a hand-kept list. The
#: list form had a blind spot for each new file on the day it was
#: written -- twice in one afternoon -- which is the same failure this
#: test exists to catch, one level up.
EXTRACTION_MODULES = tuple(sorted(
    (ROOT / "src" / "processing").glob("*.py")
))

#: The services that import those modules.
SERVICES = ("api", "scheduler")


def _settings_read_by(paths) -> set[str]:
    names: set[str] = set()
    for path in paths:
        names |= set(re.findall(r"settings\.([a-z_][a-z0-9_]*)", path.read_text()))
    return names


def _environment(service: str) -> dict:
    document = yaml.safe_load(COMPOSE.read_text())
    return document["services"][service].get("environment") or {}


SETTINGS = sorted(_settings_read_by(EXTRACTION_MODULES))


def test_the_scan_found_the_settings_at_all():
    """Guard the guard: a rename that empties the scan must not pass."""
    assert len(SETTINGS) >= 10, (
        f"only found {SETTINGS} -- the scan has stopped seeing settings "
        "references, so the checks below prove nothing."
    )
    assert "enable_llm_ner" in SETTINGS
    assert "enable_spacy_ner" in SETTINGS


@pytest.mark.parametrize("service", SERVICES)
@pytest.mark.parametrize("setting", SETTINGS)
def test_every_extraction_setting_reaches_the_container(service, setting):
    variable = setting.upper()
    environment = _environment(service)
    assert variable in environment, (
        f"{service} reads settings.{setting} but docker-compose.production.yml "
        f"never passes {variable} to it, so .env.production cannot set it and "
        "the code silently uses its default."
    )


@pytest.mark.parametrize("service", SERVICES)
def test_each_passed_value_actually_interpolates_from_the_environment(service):
    """`FOO: bar` would pin a literal and ignore .env.production."""
    environment = _environment(service)
    for setting in SETTINGS:
        value = str(environment.get(setting.upper(), ""))
        assert value.startswith("${"), (
            f"{service}.{setting.upper()} is {value!r}, a literal: "
            ".env.production cannot override it."
        )
