"""`ENABLE_SPACY_NER=false` must actually stop spaCy, not merely look like it.

Measured 9 December 2026 on all 90 gold articles: with a model
answering, the spaCy models cost ~23 points of precision *and* lose
recall, because a spaCy guess can overwrite a correct model answer in
`_resolve_type_conflicts`. Production therefore runs with them off, and
"off" has to mean no candidate reaches the ensemble from them -- not
just a flag read somewhere.

The switch defaults to True, so every install that predates it keeps
the behaviour it had.
"""

from __future__ import annotations

import pytest

from config import settings
from src.processing.entities import EntityExtractor


@pytest.fixture
def spacy_off(monkeypatch):
    monkeypatch.setattr(settings, "enable_spacy_ner", False)


@pytest.fixture
def spacy_on(monkeypatch):
    monkeypatch.setattr(settings, "enable_spacy_ner", True)


class TestTheSwitchStopsTheModelsLoading:
    def test_no_spacy_model_is_loaded_when_it_is_off(self, spacy_off):
        extractor = EntityExtractor(languages=["mk", "sq", "en"])
        assert extractor._nlp_models == {}

    def test_the_models_do_load_when_it_is_on(self, spacy_on):
        extractor = EntityExtractor(languages=["mk", "sq", "en"])
        # The install may genuinely lack the model files; what must not
        # happen is the loader being skipped while the switch says on.
        assert extractor._nlp_models != {} or not EntityExtractor.SPACY_MODELS

    def test_the_default_is_on_so_nothing_changes_for_an_existing_install(self):
        assert settings.enable_spacy_ner is True


class TestNoSpacyCandidateSurvivesTheSwitch:
    """The flag is only worth having if it reaches the output."""

    #: Names the curated registry does not hold, so anything the
    #: extractor returns for them came from a model, not the lexicon.
    TEXT = (
        "Наташа Петровска и Бобан Стефановски се сретнаа во Битола. "
        "Претставникот на Лукоил зборуваше за договорот."
    )

    def test_off_returns_only_what_the_registry_knows(self, spacy_off):
        extractor = EntityExtractor(languages=["mk", "sq", "en"])
        result = extractor.extract(self.TEXT, language="mk", max_entities=200)
        from_spacy = [
            entity for entity in result.entities
            if "spacy_ner" in (entity.provenance or [])
        ]
        assert from_spacy == [], (
            "ENABLE_SPACY_NER=false but a spaCy-provenance entity reached "
            f"the output: {[e.name for e in from_spacy]}"
        )

    def test_the_text_is_one_spacy_would_have_answered_on(self, spacy_on):
        """A control: without it, the test above passes on empty input.

        If spaCy returns nothing here even when switched on, the test
        above proves nothing, and this says so instead of staying green.
        """
        extractor = EntityExtractor(languages=["mk", "sq", "en"])
        if not extractor._nlp_models:
            pytest.skip("no spaCy model installed; the control cannot run")
        result = extractor.extract(self.TEXT, language="mk", max_entities=200)
        from_spacy = [
            entity for entity in result.entities
            if "spacy_ner" in (entity.provenance or [])
        ]
        assert from_spacy, (
            "The fixture text produced no spaCy candidate even with spaCy "
            "on, so the off-case test would pass whether or not the "
            "switch works. Pick a text spaCy answers on."
        )
