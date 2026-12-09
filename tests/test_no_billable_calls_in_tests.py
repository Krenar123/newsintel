"""No test may send a billable request, whatever is in the owner's `.env`.

`config.settings` reads `.env`. Once a real `AI_API_KEY` is configured
on a development machine -- the normal state now, not an exotic one --
every test that builds a plain `EntityExtractor` would call the API for
real. That is non-deterministic, needs the network, and is billed to
whoever ran `pytest`. It happened: one suite run spent $0.000221 before
`tests/conftest.py` started forcing the arm off.

These tests guard the neutering itself. They fail if a future edit to
conftest drops it, or if some other path reaches a live client.
"""

from __future__ import annotations

import pytest

from config import settings
from src.processing.entities import EntityExtractor
from src.processing.llm_entities import LLMEntityExtractor


class TestTheSuiteCannotReachTheApi:
    @pytest.mark.parametrize(
        "switch",
        ["enable_llm_ner", "enable_ai_summaries", "enable_ai_intelligence"],
    )
    def test_every_billable_switch_is_off_for_the_whole_session(self, switch):
        """Not just the one that caught us: all of them.

        Guarding the instance rather than the property is how this
        project keeps rediscovering the same bug.
        """
        assert getattr(settings, switch) is False, (
            f"settings.{switch} is on during the suite; a test can bill."
        )

    def test_no_key_is_visible_to_the_suite(self):
        assert not settings.ai_api_key
        assert not settings.anthropic_api_key

    def test_a_default_extractor_reports_itself_unavailable(self):
        """The property every call site checks before spending."""
        assert LLMEntityExtractor().available is False

    def test_a_plain_entity_extractor_makes_no_call(self):
        """The exact shape that spent money: no arguments, real class."""
        extractor = EntityExtractor(languages=["mk", "en"])
        result = extractor.extract(
            "Снежана Тодороска изјави дека Владата ќе одлучи во Скопје.",
            language="mk",
        )
        assert result.llm is None, (
            "A no-argument EntityExtractor reported a model call. With a key "
            f"in .env that call was real and billed: {result.llm}"
        )


class TestTheFakeClientPathStillWorks:
    """Neutering must not disarm the tests that mean to exercise the arm."""

    def test_an_explicitly_enabled_extractor_with_a_client_is_available(self):
        class _Messages:
            def create(self, **_):  # pragma: no cover - never called here
                raise AssertionError("no request should be sent")

        fake = type("Client", (), {"messages": _Messages()})()
        extractor = LLMEntityExtractor(enabled=True, client=fake)
        assert extractor.available is True
