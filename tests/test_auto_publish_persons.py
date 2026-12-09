"""Publishing a model-found person without anyone reading it first.

Measured 9 December 2026 over all 90 gold articles. Of 141 person
predictions: those with two or more name tokens were 106 right and 0
wrong; single-token ones were 34 right and 1 wrong ('влен', a word
fragment). Organisations ran at 80% precision and locations at 89%, so
neither is eligible at any token count.

What these tests defend is narrow and deliberate: the gate opens for
persons with enough name to be a name, it stays shut for everything
else, it is shut by default, and anything that goes through is labelled
as a model's decision rather than a curated one.
"""

from __future__ import annotations

import pytest

from config import settings
from src.processing.entities import EntityExtractor


@pytest.fixture
def gate_open(monkeypatch):
    monkeypatch.setattr(settings, "auto_publish_model_persons", True)
    monkeypatch.setattr(settings, "auto_publish_min_name_tokens", 2)


class TestTheGateIsShutUnlessChosen:
    def test_the_default_is_off(self):
        assert settings.auto_publish_model_persons is False

    def test_a_two_token_person_is_not_published_while_it_is_off(self, monkeypatch):
        monkeypatch.setattr(settings, "auto_publish_model_persons", False)
        assert EntityExtractor._may_auto_publish("Снежана Тодороска", "person") is False


class TestWhatTheGateLetsThrough:
    @pytest.mark.parametrize("name", [
        "Снежана Тодороска",
        "Бесар Дурмиши",
        "Драган Ј. Вучиќевиќ",
        "Besar Durmishi",
    ])
    def test_a_person_with_a_full_name_goes_through(self, gate_open, name):
        assert EntityExtractor._may_auto_publish(name, "person") is True

    @pytest.mark.parametrize("name", ["влен", "Сиљановска", "Груевски"])
    def test_a_single_token_person_is_held(self, gate_open, name):
        """The one false positive in 141 was single-token."""
        assert EntityExtractor._may_auto_publish(name, "person") is False

    @pytest.mark.parametrize("entity_type", ["organization", "location"])
    def test_no_other_type_goes_through_however_long_the_name(
        self, gate_open, entity_type
    ):
        assert EntityExtractor._may_auto_publish(
            "Агенција за лекови и медицински средства", entity_type
        ) is False

    def test_the_token_floor_is_what_decides(self, gate_open, monkeypatch):
        """Raising the floor must actually hold more back."""
        assert EntityExtractor._may_auto_publish("Снежана Тодороска", "person") is True
        monkeypatch.setattr(settings, "auto_publish_min_name_tokens", 3)
        assert EntityExtractor._may_auto_publish("Снежана Тодороска", "person") is False


class TestItIsNotLabelledAsCurated:
    """`trust_tier` is what answers "why did you print this name?"."""

    def test_an_auto_published_person_says_so(self):
        from src.processing.entity_persistence import trust_tier_for

        assert trust_tier_for(True, ["model_person_auto_published"]) == (
            "model_auto_published"
        )

    def test_a_registry_entity_is_still_curated(self):
        from src.processing.entity_persistence import trust_tier_for

        assert trust_tier_for(True, ["curated_lexicon_match"]) == "curated"

    def test_an_unpublished_candidate_still_says_review(self):
        from src.processing.entity_persistence import trust_tier_for

        assert trust_tier_for(False, ["model_discovery_requires_review"]) == (
            "candidate_requires_review"
        )

    def test_an_auto_published_person_is_never_called_curated(self):
        """The failure that matters: claiming human curation falsely."""
        from src.processing.entity_persistence import trust_tier_for

        for reasons in (
            ["model_person_auto_published"],
            ["model_person_auto_published", "curated_lexicon_match"],
        ):
            assert trust_tier_for(True, reasons) != "curated", reasons
