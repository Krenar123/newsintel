"""Guards for model-proposed entities.

The one that matters is the span check. A model asked to list the names
in an article will occasionally write a name that is not in it -- most
often a plausible one, a politician who belongs to the story but was
not mentioned -- and a false name in the review queue is worse than a
missing one: a reviewer approves it, it becomes a client-facing entity,
and nothing in the product can tell afterwards that the article never
said it.
"""

import json
import types

import pytest

from src.processing.llm_entities import (
    LLMEntityExtractor,
    find_spans,
)

TEXT = (
    "Премиерот Христијан Мицкоски изјави дека Владата ќе продолжи со реформите.\n"
    "Пратеникот Бујар Јанкулоски го нападна министерот во Собранието."
)


def _client(payload, *, input_tokens=900, output_tokens=120, raw=None):
    """A stand-in for anthropic.Anthropic that returns one canned response."""
    text = raw if raw is not None else json.dumps(payload, ensure_ascii=False)

    class Messages:
        def __init__(self):
            self.params = None
            self.calls = 0

        def create(self, **params):
            self.calls += 1
            self.params = params
            return types.SimpleNamespace(
                content=[types.SimpleNamespace(type="text", text=text)],
                usage=types.SimpleNamespace(
                    input_tokens=input_tokens, output_tokens=output_tokens
                ),
            )

    return types.SimpleNamespace(messages=Messages())


def _entity(name, entity_type, span):
    return {"name": name, "type": entity_type, "span": span}


def test_a_name_that_is_not_in_the_article_is_refused():
    """The hallucination guard, and the reason this module exists."""
    client = _client({"entities": [
        _entity("Христијан Мицкоски", "person", "Христијан Мицкоски"),
        _entity("Зоран Заев", "person", "Зоран Заев"),
    ]})
    result = LLMEntityExtractor(enabled=True, client=client).extract(TEXT)

    kept = {entity.name for entity in result.entities}
    assert kept == {"Христијан Мицкоски"}
    assert ("Зоран Заев", "person", "span_not_in_text") in result.dropped


def test_a_near_miss_is_refused_rather_than_repaired():
    """One letter different is the shape an invention takes."""
    client = _client({"entities": [
        _entity("Бујар Јанкулоски", "person", "Бујар Јанкулевски"),
    ]})
    result = LLMEntityExtractor(enabled=True, client=client).extract(TEXT)

    assert result.entities == []
    assert result.dropped[0][2] == "span_not_in_text"


def test_an_inflected_span_is_found_and_offsets_index_the_original_text():
    """Macedonian attaches the definite article, so the span a model
    copies rarely equals the name it reports."""
    client = _client({"entities": [
        _entity("Собрание", "organization", "Собранието"),
    ]})
    result = LLMEntityExtractor(enabled=True, client=client).extract(TEXT)

    assert [entity.name for entity in result.entities] == ["Собрание"]
    start, end = result.entities[0].spans[0]
    assert TEXT[start:end] == "Собранието"


def test_a_span_is_matched_across_a_line_break():
    text = "Владата\nна Република Северна Македонија одлучи."
    assert find_spans(text, "Владата на Република Северна Македонија")


def test_a_span_that_is_absent_matches_nothing():
    assert find_spans(TEXT, "Талат Џафери") == ()


def test_every_occurrence_becomes_a_mention():
    text = "Мицкоски рече. Подоцна Мицкоски повтори. Мицкоски замина."
    client = _client({"entities": [_entity("Мицкоски", "person", "Мицкоски")]})
    result = LLMEntityExtractor(enabled=True, client=client).extract(text)

    assert result.entities[0].mention_count == 3


def test_an_unknown_type_is_refused():
    client = _client({"entities": [_entity("Нешто", "spaceship", "Премиерот")]})
    result = LLMEntityExtractor(enabled=True, client=client).extract(TEXT)

    assert result.entities == []
    assert result.dropped[0][2] == "unknown_type"


def test_one_entity_is_listed_once_however_often_the_model_repeats_it():
    client = _client({"entities": [
        _entity("Христијан Мицкоски", "person", "Христијан Мицкоски"),
        _entity("христијан мицкоски", "person", "Христијан Мицкоски"),
    ]})
    result = LLMEntityExtractor(enabled=True, client=client).extract(TEXT)

    assert len(result.entities) == 1


def test_an_unparseable_response_is_reported_and_does_not_raise():
    client = _client(None, raw="I'm sorry, I can't help with that.")
    result = LLMEntityExtractor(enabled=True, client=client).extract(TEXT)

    assert result.called is True
    assert result.ok is False
    assert result.entities == []
    assert "Unparseable" in result.reason


def test_a_failing_call_is_reported_and_does_not_raise():
    class Exploding:
        def create(self, **params):
            raise RuntimeError("upstream is down")

    client = types.SimpleNamespace(messages=Exploding())
    result = LLMEntityExtractor(enabled=True, client=client).extract(TEXT)

    assert result.called is True and result.ok is False
    assert "upstream is down" in result.reason


def test_nothing_is_sent_when_the_feature_is_off():
    """Fail closed: the switch, not the presence of a client, decides."""
    client = _client({"entities": []})
    result = LLMEntityExtractor(enabled=False, client=client).extract(TEXT)

    assert result.called is False
    assert client.messages.calls == 0


def test_the_request_pins_the_schema_and_the_cheap_effort():
    """Without the schema the response is free-form and parsing is a
    coin flip; without low effort every ingested article pays for
    thinking tokens it does not need."""
    client = _client({"entities": []})
    LLMEntityExtractor(enabled=True, client=client).extract(TEXT, language="mk")

    params = client.messages.params
    assert params["output_config"]["format"]["type"] == "json_schema"
    assert params["output_config"]["format"]["schema"]["additionalProperties"] is False
    assert params["output_config"]["effort"] == "low"
    assert "thinking" not in params
    assert "mk" in params["messages"][0]["content"]


def test_cost_is_priced_from_the_reported_usage():
    client = _client({"entities": []}, input_tokens=1_000_000, output_tokens=1_000_000)
    result = LLMEntityExtractor(enabled=True, client=client).extract(TEXT)

    # One million of each, at the configured bulk rates.
    assert result.cost_usd == pytest.approx(0.10 + 0.50)


def test_a_run_on_a_more_expensive_model_is_not_priced_as_haiku():
    """The cost figure feeds a pricing decision. Reporting the bulk
    rates for a run on Opus understates the bill forty-fold."""
    client = _client({"entities": []}, input_tokens=1_000_000, output_tokens=0)
    result = LLMEntityExtractor(
        enabled=True, client=client, model="claude-opus-5-5"
    ).extract(TEXT)

    assert result.cost_usd == pytest.approx(4.00)


def test_an_unrecognised_model_still_reports_a_cost():
    client = _client({"entities": []}, input_tokens=1_000_000, output_tokens=0)
    result = LLMEntityExtractor(
        enabled=True, client=client, model="some-future-model"
    ).extract(TEXT)

    assert result.cost_usd > 0
