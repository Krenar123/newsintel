"""Sentiment toward a named entity, from a model that reads the language.

Measured 9 December 2026 on 45 production mentions:

    arm             overall   negative recall
    always-neutral    73.3%      0/6
    vader              75.6%      0/6
    llm                88.9%      6/6, no false positives

33 of 45 are neutral, so overall accuracy is nearly meaningless on its
own -- answering "neutral" every time scores 73.3%. Negative recall is
what this product lives on: alerts fire on it, search filters on it,
risk scoring reads it, and it was zero.

These tests guard the edges rather than the headline: an index the
request never asked about must not be scored, a stance outside the
three must not be stored, and a failed call must fall back to VADER
rather than leave the mention unscored.
"""

from __future__ import annotations

import json
import types

import pytest

from config import settings
from src.processing.llm_sentiment import (
    STANCE_SCORES,
    LLMSentimentAnalyzer,
    SentimentBatch,
)


def _raw(pairs):
    return json.dumps({"items": [{"id": i, "stance": s} for i, s in pairs]})


def _client(raw: str):
    class _Messages:
        def create(self, **_):
            return types.SimpleNamespace(
                content=[types.SimpleNamespace(type="text", text=raw)],
                usage=types.SimpleNamespace(input_tokens=900, output_tokens=60),
            )
    return types.SimpleNamespace(messages=_Messages())


class TestItIsOffUntilChosen:
    def test_the_default_is_off(self):
        assert settings.enable_llm_sentiment is False

    def test_an_unconfigured_analyzer_is_unavailable(self):
        assert LLMSentimentAnalyzer().available is False


class TestOnlyWhatWasAskedAboutIsScored:
    def test_an_index_outside_the_request_is_dropped(self):
        """Scoring item 9 of a 2-item request would score the wrong
        entity -- silently, and with a plausible-looking number."""
        batch = LLMSentimentAnalyzer.parse(
            _raw([(0, "negative"), (9, "positive")]), expected=2
        )
        assert batch.stances == {0: "negative"}
        assert batch.score_for(9) is None

    @pytest.mark.parametrize("index", [-1, 2, 99])
    def test_no_out_of_range_index_survives(self, index):
        batch = LLMSentimentAnalyzer.parse(
            _raw([(index, "negative")]), expected=2
        )
        assert batch.stances == {}

    @pytest.mark.parametrize("stance", [
        "furious", "very negative", "NEG", "", "mixed", "0.5",
    ])
    def test_a_stance_outside_the_three_is_dropped(self, stance):
        """`search/engine.py` filters on a float band; an unmapped
        stance would have to become some number, and any choice there
        is a guess."""
        batch = LLMSentimentAnalyzer.parse(_raw([(0, stance)]), expected=1)
        assert batch.stances == {}
        assert batch.score_for(0) is None

    @pytest.mark.parametrize("stance,score", sorted(STANCE_SCORES.items()))
    def test_each_real_stance_maps_to_its_score(self, stance, score):
        batch = LLMSentimentAnalyzer.parse(_raw([(0, stance)]), expected=1)
        assert batch.score_for(0) == pytest.approx(score)

    def test_the_scores_land_in_the_bands_the_product_filters_on(self):
        """-0.05/+0.05 in search/engine.py, and alert thresholds."""
        assert STANCE_SCORES["negative"] <= -0.05
        assert STANCE_SCORES["positive"] >= 0.05
        assert -0.05 < STANCE_SCORES["neutral"] < 0.05

    @pytest.mark.parametrize("raw", ["", "nonsense", "[]", '{"items": 3}'])
    def test_a_broken_response_scores_nothing(self, raw):
        batch = LLMSentimentAnalyzer.parse(raw, expected=2)
        assert batch.stances == {}
        assert batch.ok is False


class TestOneCallCoversTheWholeArticle:
    def test_every_item_is_numbered_in_the_prompt(self):
        analyzer = LLMSentimentAnalyzer(enabled=True, client=_client("{}"))
        prompt = analyzer.build_prompt([("Петар", "ctx one"), ("Марија", "ctx two")])
        assert "[0]" in prompt and "[1]" in prompt
        assert "Петар" in prompt and "Марија" in prompt

    def test_each_context_is_capped_so_one_article_cannot_cost_a_fortune(self):
        analyzer = LLMSentimentAnalyzer(enabled=True, client=_client("{}"))
        # A character the English instructions cannot contain, or this
        # counts the "y"s in "by" and "they" and proves nothing.
        filler = "Ж" * 20_000
        prompt = analyzer.build_prompt([("E", filler)])
        assert prompt.count("Ж") <= int(settings.llm_sentiment_max_chars_per_item)
        assert "Ж" in prompt, "the control: the context must reach the prompt at all"

    def test_an_article_with_too_many_entities_is_truncated_not_refused(self):
        analyzer = LLMSentimentAnalyzer(
            enabled=True,
            client=_client(_raw([(i, "neutral") for i in range(5)])),
        )
        many = [(f"E{i}", f"context {i}") for i in range(500)]
        batch = analyzer.score_many(many)
        assert batch.ok is True
        assert len(batch.stances) <= int(settings.llm_sentiment_max_items)

    def test_a_blank_context_is_not_sent(self):
        analyzer = LLMSentimentAnalyzer(enabled=True, client=_client(_raw([])))
        batch = analyzer.score_many([("E", "   "), ("F", "")])
        assert batch.called is False
        assert "Nothing to score" in batch.reason


class TestTheRequestShape:
    def test_it_sends_a_closed_schema_and_no_thinking(self):
        params = LLMSentimentAnalyzer(
            enabled=True, client=_client("{}")
        ).request_params([("E", "c")])
        output = params["output_config"]
        assert output["format"]["type"] == "json_schema"
        enum = output["format"]["schema"]["properties"]["items"]["items"][
            "properties"]["stance"]["enum"]
        assert sorted(enum) == sorted(STANCE_SCORES)
        assert "thinking" not in params


class TestTheBatchHelper:
    def test_score_for_is_none_when_nothing_was_scored(self):
        assert SentimentBatch().score_for(0) is None
