"""Summarising in bulk, at half the price and the same standard.

A backfill is not waiting on any of its summaries, which is the whole
case for the Batch API: the same model and the same prompt for half
the money. The risk in adding a second path to the provider is that it
becomes a second answer to "is this grounded" -- and the cheap path is
not the one that should get the weaker one. So submission and
collection are built from the same request builder, the same prompt
builder and the same validator as the live call, and the tests below
exist mostly to keep that true.

The other half is what the per-article call was spending. Haiku runs
adaptive thinking at medium effort by default and thinking bills as
output, on every ingested article, to summarise three sentences. It
runs at the bottom of the effort range now.
"""

import json
from types import SimpleNamespace

import pytest

from config import settings
from src.intelligence.grounded_ai import GroundedAI


def _item(custom_id=1, title="Budget session", text="The council met. " * 40):
    return {
        "custom_id": custom_id,
        "title": title,
        "text": text,
        "output_language": "Macedonian",
        "sentence_count": 3,
    }


def _good_payload(quote="The council met."):
    return {
        "answer": f"The council met to discuss the budget. [S1]",
        "summary": f"The council met to discuss the budget. [S1]",
        "suggested_actions": [],
        "claims": [{
            "text": "The council met to discuss the budget. [S1]",
            "citation_labels": ["S1"],
            "evidence_quotes": [{"label": "S1", "quote": quote}],
        }],
    }


class _FakeBatches:
    def __init__(self, outcome):
        self.outcome = outcome
        self.submitted = None

    def create(self, requests):
        self.submitted = requests
        return SimpleNamespace(id="batch_test")

    def retrieve(self, batch_id):
        return SimpleNamespace(processing_status="ended")

    def results(self, batch_id):
        return iter(self.outcome)


class _FakeClient:
    def __init__(self, outcome):
        self.messages = SimpleNamespace(batches=_FakeBatches(outcome))


def _result(custom_id, payload, result_type="succeeded"):
    if result_type != "succeeded":
        return SimpleNamespace(
            custom_id=str(custom_id),
            result=SimpleNamespace(type=result_type),
        )
    return SimpleNamespace(
        custom_id=str(custom_id),
        result=SimpleNamespace(
            type="succeeded",
            message=SimpleNamespace(content=[
                SimpleNamespace(type="text", text=json.dumps(payload)),
            ]),
        ),
    )


@pytest.fixture
def ai(monkeypatch):
    instance = GroundedAI(enabled=True, provider="anthropic", api_key="test-key")
    assert instance.available
    return instance


class TestTheCheapPathIsAskedTheSameThing:
    def test_a_batched_request_matches_the_live_one(self, ai, monkeypatch):
        """Two prompt builders would drift, and the summaries would
        quietly stop matching each other."""
        client = _FakeClient([])
        monkeypatch.setattr(ai, "_client", lambda: client)
        item = _item()

        ai.submit_summary_batch([item])

        sent = client.messages.batches.submitted[0]
        request = ai.summary_request(
            title=item["title"], text=item["text"],
            output_language=item["output_language"],
            sentence_count=item["sentence_count"],
        )
        expected = ai.build_prompt(
            request["task"], request["instructions"], request["evidence"],
        )
        assert sent["params"]["messages"][0]["content"] == expected
        assert sent["params"]["system"] == GroundedAI.SYSTEM

    def test_it_runs_on_the_bulk_model_at_bulk_effort(self, ai, monkeypatch):
        client = _FakeClient([])
        monkeypatch.setattr(ai, "_client", lambda: client)

        ai.submit_summary_batch([_item()])

        params = client.messages.batches.submitted[0]["params"]
        assert params["model"] == ai.bulk_model
        assert params["output_config"] == {"effort": settings.ai_bulk_effort}

    def test_the_article_id_rides_along(self, ai, monkeypatch):
        """Batch results come back in no particular order."""
        client = _FakeClient([])
        monkeypatch.setattr(ai, "_client", lambda: client)

        ai.submit_summary_batch([_item(custom_id=7), _item(custom_id=99)])

        ids = [row["custom_id"] for row in client.messages.batches.submitted]
        assert ids == ["7", "99"]


class TestTheCheapPathIsHeldToTheSameStandard:
    def test_a_grounded_summary_is_accepted(self, ai, monkeypatch):
        item = _item()
        client = _FakeClient([_result(item["custom_id"], _good_payload())])
        monkeypatch.setattr(ai, "_client", lambda: client)

        results = ai.collect_summary_batch("batch_test", [item])

        assert results["1"].accepted, results["1"].reason
        assert "council met" in results["1"].payload["summary"]

    def test_an_invented_citation_is_rejected(self, ai, monkeypatch):
        """The label does not exist in the evidence it was given."""
        item = _item()
        payload = _good_payload()
        payload["summary"] = "The mayor resigned. [S4]"
        payload["answer"] = "The mayor resigned. [S4]"
        client = _FakeClient([_result(item["custom_id"], payload)])
        monkeypatch.setattr(ai, "_client", lambda: client)

        results = ai.collect_summary_batch("batch_test", [item])

        assert not results["1"].accepted
        assert results["1"].reason

    def test_a_quote_that_is_not_in_the_article_is_rejected(self, ai, monkeypatch):
        """The evidence-support check, which is the one that stops a
        fluent invention reaching a client."""
        item = _item()
        payload = _good_payload(quote="The council voted to dissolve itself.")
        client = _FakeClient([_result(item["custom_id"], payload)])
        monkeypatch.setattr(ai, "_client", lambda: client)

        results = ai.collect_summary_batch("batch_test", [item])

        assert not results["1"].accepted, results["1"].payload

    def test_unparseable_output_is_rejected_not_raised(self, ai, monkeypatch):
        item = _item()
        entry = SimpleNamespace(
            custom_id="1",
            result=SimpleNamespace(
                type="succeeded",
                message=SimpleNamespace(content=[
                    SimpleNamespace(type="text", text="not json at all"),
                ]),
            ),
        )
        client = _FakeClient([entry])
        monkeypatch.setattr(ai, "_client", lambda: client)

        results = ai.collect_summary_batch("batch_test", [item])

        assert not results["1"].accepted
        assert "Unparseable" in results["1"].reason

    def test_a_failed_batch_entry_is_reported_not_dropped(self, ai, monkeypatch):
        item = _item()
        client = _FakeClient([_result("1", None, result_type="errored")])
        monkeypatch.setattr(ai, "_client", lambda: client)

        results = ai.collect_summary_batch("batch_test", [item])

        assert not results["1"].accepted
        assert "errored" in results["1"].reason

    def test_an_unexpected_id_is_not_written_against_some_article(
        self, ai, monkeypatch
    ):
        item = _item(custom_id=1)
        client = _FakeClient([_result(999, _good_payload())])
        monkeypatch.setattr(ai, "_client", lambda: client)

        results = ai.collect_summary_batch("batch_test", [item])

        assert "999" not in results


class TestTheLiveCallStoppedPayingToThink:
    def test_a_summary_asks_for_low_effort(self, ai, monkeypatch):
        """Thinking bills as output, and every ingested article paid
        for it to write three sentences."""
        captured = {}

        def fake_call(prompt, max_tokens, model=None, effort=None):
            captured.update(model=model, effort=effort, max_tokens=max_tokens)
            return json.dumps(_good_payload())

        monkeypatch.setattr(ai, "_call_anthropic", fake_call)

        ai.summarize_article(
            title="Budget session", text="The council met. " * 40,
            output_language="Macedonian", sentence_count=3,
        )

        assert captured["effort"] == settings.ai_bulk_effort == "low"
        assert captured["model"] == ai.bulk_model

    def test_client_facing_work_is_not_forced_down_with_it(self, ai):
        """The briefings and chat answers a client reads are the one
        place worth paying for deliberation. Read off the request body,
        not off a stub: the effort lands in output_config, and a default
        applied there would never reach the caller's argument."""
        params = ai._message_params("prompt", 600, ai.model, None)

        assert "output_config" not in params, params
        assert params["model"] == ai.model != ai.bulk_model

    def test_a_bulk_request_carries_the_effort_into_the_body(self, ai):
        params = ai._message_params("prompt", 600, ai.bulk_model, "low")

        assert params["output_config"] == {"effort": "low"}


class TestTheInputCapIsOneNumber:
    def test_the_summariser_honours_it(self, ai):
        settings_cap = settings.ai_summary_input_chars
        request = ai.summary_request(
            title="t", text="x" * (settings_cap + 5000),
            output_language="Macedonian", sentence_count=3,
        )

        assert len(request["evidence"][0]["content"]) == settings_cap


class TestTheBackfillEstimateIsHonest:
    def test_it_prices_batch_at_half(self):
        from scripts.backfill_summaries import estimate

        # Enough articles that the two figures differ by more than
        # the rounding; at a hundred they both round to zero.
        items = [
            {**_item(custom_id=index), "text": "The council met. " * 400}
            for index in range(20_000)
        ]

        plan = estimate(items)

        assert plan["articles"] == 20_000
        assert plan["cost_standard"] > 1.0, plan
        assert plan["cost_batch"] == pytest.approx(plan["cost_standard"] / 2, rel=0.01)

    def test_it_counts_only_what_is_sent(self):
        """The cap is what reaches the provider, so an article twice
        the cap must not be costed at twice the price."""
        from scripts.backfill_summaries import estimate

        cap = settings.ai_summary_input_chars
        at_cap = estimate([{**_item(), "text": "x" * cap}])
        over_cap = estimate([{**_item(), "text": "x" * cap * 3}])

        assert at_cap["input_tokens"] == over_cap["input_tokens"]
