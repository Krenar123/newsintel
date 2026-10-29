"""The Messages request must stay valid on API version 2026-10-21."""

import re
from dataclasses import dataclass

import pytest

from config import settings
from src.intelligence.grounded_ai import GroundedAI


# Rejected with a 400 on every model from this API version on.
REMOVED_SAMPLING_PARAMETERS = ("temperature", "top_p", "top_k")


@dataclass
class _TextBlock:
    text: str
    type: str = "text"


class _FakeMessages:
    def __init__(self, recorder):
        self._recorder = recorder

    def create(self, **kwargs):
        self._recorder["request"] = kwargs
        return type("Response", (), {"content": [_TextBlock("{}")]})()


class _FakeClient:
    def __init__(self, recorder):
        self.messages = _FakeMessages(recorder)


@pytest.fixture
def record(monkeypatch):
    """Build a GroundedAI whose provider calls are captured instead of sent."""
    import anthropic

    def build(**overrides):
        recorder = {}

        def fake_constructor(**kwargs):
            recorder["client"] = kwargs
            return _FakeClient(recorder)

        monkeypatch.setattr(anthropic, "Anthropic", fake_constructor)
        ai = GroundedAI(
            enabled=True, provider="anthropic", api_key="test-key", **overrides
        )
        return ai, recorder

    return build


@pytest.fixture
def sent_request(record):
    """Capture the keyword arguments handed to messages.create."""
    ai, recorder = record()
    ai._call_anthropic("prompt body", max_tokens=100)
    return recorder


def _generate(ai):
    return ai.generate_json(
        task="Explain the coverage.",
        instructions="Stay inside the evidence.",
        evidence=[{"label": "S1", "title": "A report", "claim": "Something happened."}],
    )


def _summarize(ai):
    return ai.summarize_article(
        title="A report",
        text="Something happened.",
        output_language="English",
        sentence_count=2,
    )


@pytest.mark.parametrize("parameter", REMOVED_SAMPLING_PARAMETERS)
def test_request_sends_no_sampling_parameters(sent_request, parameter):
    assert parameter not in sent_request["request"]


def test_request_keeps_the_parameters_that_still_exist(sent_request):
    request = sent_request["request"]
    assert request["max_tokens"] == 100
    assert request["model"] == settings.ai_response_model
    assert request["system"]


def test_messages_use_a_plain_dict(sent_request):
    """MessageParam is a union in v2; a dict literal is the portable form."""
    messages = sent_request["request"]["messages"]
    assert messages == [{"role": "user", "content": "prompt body"}]


def test_client_is_built_with_one_credential(sent_request):
    """Passing two credentials raises ValueError in v2."""
    client_kwargs = sent_request["client"]
    credentials = [
        name for name in ("api_key", "auth_token", "credentials", "config", "profile")
        if client_kwargs.get(name) is not None
    ]
    assert credentials == ["api_key"]


def test_configured_model_is_not_a_dated_snapshot():
    """Dated aliases such as claude-haiku-4-5-20251001 are not current ids."""
    assert not re.search(r"-\d{8}$", settings.ai_model), settings.ai_model


def test_client_facing_generation_uses_the_response_model(record):
    ai, recorder = record()
    _generate(ai)
    assert recorder["request"]["model"] == settings.ai_response_model


def test_bulk_summarisation_uses_the_cheaper_model(record):
    """Summaries run on every ingested article, so they stay on the bulk model."""
    ai, recorder = record()
    _summarize(ai)
    assert recorder["request"]["model"] == settings.ai_model


def test_the_two_tiers_are_actually_different_models():
    assert settings.ai_response_model != settings.ai_model


def test_an_explicit_model_overrides_both_tiers(record):
    ai, recorder = record(model="claude-sonnet-5-5")
    _generate(ai)
    assert recorder["request"]["model"] == "claude-sonnet-5-5"
    _summarize(ai)
    assert recorder["request"]["model"] == "claude-sonnet-5-5"


def test_metadata_reports_the_model_that_ran(record):
    ai, recorder = record()
    assert _generate(ai).metadata()["model"] == settings.ai_response_model
    assert _summarize(ai).metadata()["model"] == settings.ai_model
