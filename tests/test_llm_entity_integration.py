"""The model's candidates in the ensemble, and the gate they do not open.

The point of adding a model to entity extraction is recall: the local
models miss most Macedonian names. The risk is that a wider net quietly
becomes a wider published set. These hold the line in both directions.
"""

import json
import types

import pytest

from src.processing.entities import EntityExtractor
from src.processing.llm_entities import LLMEntityExtractor

# Two invented officials, so no registry entry and no spaCy habit can
# account for a hit. The names are plausible Macedonian surnames.
TEXT = (
    "Директорката Снежана Тодороска денес се обрати во Крушево.\n"
    "Таа рече дека Агенцијата за млади ќе ја разгледа пријавата. "
    "Снежана Тодороска додаде дека Агенцијата за млади работи според законот."
)


def _extractor_with(payload):
    text = json.dumps(payload, ensure_ascii=False)

    class Messages:
        def create(self, **params):
            return types.SimpleNamespace(
                content=[types.SimpleNamespace(type="text", text=text)],
                usage=types.SimpleNamespace(input_tokens=800, output_tokens=90),
            )

    extractor = EntityExtractor(languages=["mk", "en"])
    extractor._llm = LLMEntityExtractor(
        enabled=True, client=types.SimpleNamespace(messages=Messages())
    )
    return extractor


@pytest.fixture(scope="module")
def discovered():
    return _extractor_with({"entities": [
        {"name": "Снежана Тодороска", "type": "person", "span": "Снежана Тодороска"},
        {"name": "Агенција за млади", "type": "organization",
         "span": "Агенцијата за млади"},
    ]}).extract(TEXT, language="mk")


def test_a_name_only_the_model_found_reaches_the_result(discovered):
    found = {entity.canonical_name for entity in discovered.entities}
    assert "снежана тодороска" in found


def test_a_model_candidate_is_admitted_on_its_own_vote():
    """Without this it needs a second model to agree, and the second
    model is the one that cannot read Macedonian.

    The candidate below is the shape the shape-heuristics refuse: a
    single-token person name with no cue word anywhere near it. A model
    that read the sentence said it is a person, and the span check
    proved the word is in the article; that is the evidence the rule
    accepts.
    """
    candidate = {
        "name": "Фросина",
        "canonical_name": "фросина",
        "entity_type": "person",
        "count": 1,
        "contexts": ["Фросина замина."],
        "model_votes": {LLMEntityExtractor.PROVENANCE},
        "model_score": 0.0,
    }
    assert EntityExtractor._candidate_should_keep(candidate) is True

    # The same candidate from a local model alone is still refused.
    assert EntityExtractor._candidate_should_keep(
        {**candidate, "model_votes": {"spacy_ner"}}
    ) is False


def test_a_model_candidate_is_never_publishable(discovered):
    """The review gate is the whole reason a wider net is safe."""
    for entity in discovered.entities:
        if LLMEntityExtractor.PROVENANCE in entity.provenance:
            assert entity.publishable is False
            assert "model_discovery_requires_review" in entity.decision_reasons


def test_mentions_are_counted_from_the_article(discovered):
    person = next(
        entity for entity in discovered.entities
        if entity.canonical_name == "снежана тодороска"
    )
    assert person.mention_count == 2


def test_a_name_the_model_invented_never_reaches_the_result():
    result = _extractor_with({"entities": [
        {"name": "Христијан Мицкоски", "type": "person", "span": "Христијан Мицкоски"},
    ]}).extract(TEXT, language="mk")

    assert "христијан мицкоски" not in {
        entity.canonical_name for entity in result.entities
    }


def test_no_call_and_a_call_that_found_nothing_are_told_apart():
    """The spaCy failure was silent for two weeks because the result
    could not say whether a model had run."""
    quiet = EntityExtractor(languages=["mk", "en"]).extract(TEXT, language="mk")
    assert quiet.llm is None

    empty = _extractor_with({"entities": []}).extract(TEXT, language="mk")
    assert empty.llm is not None
    assert empty.llm["called"] is True and empty.llm["entities"] == 0


def test_the_result_carries_what_the_call_cost(discovered):
    assert discovered.llm["input_tokens"] == 800
    assert discovered.llm["cost_usd"] > 0


def test_a_failed_call_leaves_the_local_extraction_intact():
    class Exploding:
        def create(self, **params):
            raise RuntimeError("no")

    extractor = EntityExtractor(languages=["mk", "en"])
    extractor._llm = LLMEntityExtractor(
        enabled=True, client=types.SimpleNamespace(messages=Exploding())
    )
    result = extractor.extract(
        "Премиерот Христијан Мицкоски беше во Скопје.", language="mk"
    )

    assert result.llm["ok"] is False
    # The curated registry still answers, which is what fail-closed means.
    assert "христијан мицкоски" in {e.canonical_name for e in result.entities}
