"""Categorisation by the model that can actually read the corpus.

Measured 9 December 2026 on 40 random production articles:

    arm       overall     mk       sq
    keyword     2.5%     1/33     0/7
    ml         10.0%     4/33     0/7
    llm        90.0%    29/33     7/7

Ten categories, so 10% is chance -- which is what the shipped TF-IDF
arm scores, while reporting 0.71 to 0.95 confidence. Neither local arm
had ever classified a single Albanian article correctly, and the corpus
is 99.6% Macedonian and Albanian.

What matters here is not the headline number but the edges: a category
outside the taxonomy must be refused rather than stored, a failed call
must fall back rather than leave the article uncategorised, and the
whole thing must stay off until someone turns it on.
"""

from __future__ import annotations

import json
import types

import pytest

from config import settings
from src.processing.categorizer import Categorizer
from src.processing.llm_categorizer import CATEGORIES, LLMCategorizer


def _client(raw: str):
    class _Messages:
        def create(self, **_params):
            return types.SimpleNamespace(
                content=[types.SimpleNamespace(type="text", text=raw)],
                usage=types.SimpleNamespace(input_tokens=700, output_tokens=20),
            )
    return types.SimpleNamespace(messages=_Messages())


def _raw(category, confidence=0.9):
    return json.dumps({"category": category, "confidence": confidence})


class TestItIsOffUntilChosen:
    def test_the_default_is_off(self):
        assert settings.enable_llm_categorizer is False

    def test_an_unconfigured_arm_reports_unavailable(self):
        assert LLMCategorizer().available is False

    def test_the_categoriser_still_answers_without_it(self):
        """Turning nothing on must leave the old behaviour intact."""
        result = Categorizer().categorize("Работнички и МЗТ во финалето", "")
        assert result.category
        assert result.method in {"keyword", "ml"}


class TestTheTaxonomyIsClosed:
    @pytest.mark.parametrize("category", list(CATEGORIES))
    def test_every_real_category_is_accepted(self, category):
        parsed = LLMCategorizer.parse(_raw(category))
        assert parsed.ok is True
        assert parsed.category == category

    @pytest.mark.parametrize("category", [
        "sport", "POLITICS!", "lifestyle", "entertainment", "", "null",
    ])
    def test_anything_else_is_refused(self, category):
        """Everything downstream filters on these ten names, so an
        eleventh is worse than no answer at all."""
        parsed = LLMCategorizer.parse(_raw(category))
        assert parsed.ok is False
        assert parsed.category == ""

    def test_case_and_padding_do_not_smuggle_one_in(self):
        assert LLMCategorizer.parse(_raw("  PoLiTiCs  ")).category == "politics"

    @pytest.mark.parametrize("raw", ["", "not json", "[]", '{"category": 7}'])
    def test_a_broken_response_is_refused_not_guessed(self, raw):
        assert LLMCategorizer.parse(raw).ok is False

    @pytest.mark.parametrize("value,expected", [
        (1.7, 1.0), (-3, 0.0), ("high", 0.0), (None, 0.0), (0.42, 0.42),
    ])
    def test_confidence_is_clamped(self, value, expected):
        raw = json.dumps({"category": "politics", "confidence": value})
        assert LLMCategorizer.parse(raw).confidence == pytest.approx(expected)


class TestTheCategoriserPrefersIt:
    def test_a_good_answer_is_used_and_labelled_llm(self, monkeypatch):
        categorizer = Categorizer()
        categorizer._llm = LLMCategorizer(
            enabled=True, client=_client(_raw("politics", 0.88))
        )
        result = categorizer.categorize("СДСМ бара стопирање на тендерот", "СДСМ")
        assert result.category == "politics"
        assert result.confidence == pytest.approx(0.88)
        assert result.method == "llm"

    def test_a_refused_answer_falls_back_rather_than_losing_the_article(self):
        """10% beats no category at all."""
        categorizer = Categorizer()
        categorizer._llm = LLMCategorizer(
            enabled=True, client=_client(_raw("lifestyle"))
        )
        result = categorizer.categorize("Работнички и МЗТ во финалето", "")
        # `general` is the keyword arm's own "no match", an eleventh
        # value the local arms emit and the model taxonomy excludes on
        # purpose -- 2,949 production articles carry it.
        assert result.category in set(CATEGORIES) | {"general"}
        assert result.method in {"keyword", "ml"}

    def test_a_raised_exception_falls_back_too(self):
        class _Boom:
            class messages:
                @staticmethod
                def create(**_):
                    raise RuntimeError("network gone")

        categorizer = Categorizer()
        categorizer._llm = LLMCategorizer(enabled=True, client=_Boom())
        result = categorizer.categorize("Работнички и МЗТ во финалето", "")
        assert result.category in set(CATEGORIES) | {"general"}
        assert result.method in {"keyword", "ml"}


class TestTheRequestIsShapedTheWayTheApiExpects:
    def test_it_sends_a_closed_schema_and_low_effort(self):
        params = LLMCategorizer(enabled=True, client=_client("{}")).request_params(
            "title", "text"
        )
        output = params["output_config"]
        assert output["format"]["type"] == "json_schema"
        assert output["format"]["schema"]["properties"]["category"]["enum"] == (
            list(CATEGORIES)
        )
        assert output["effort"] == settings.llm_categorizer_effort
        assert "thinking" not in params

    def test_the_article_is_capped_so_one_long_piece_cannot_cost_a_fortune(self):
        long_text = "x" * 50_000
        prompt = LLMCategorizer(enabled=True, client=_client("{}")).build_prompt(
            "t", long_text
        )
        assert prompt.count("x") <= int(settings.llm_categorizer_max_chars)
