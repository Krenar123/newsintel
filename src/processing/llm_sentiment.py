"""How a named entity is portrayed, from a model that reads the language.

The shipped analyser is VADER, whose own docstring in this repository
says it "works out of the box for English". The corpus is 99.6%
Macedonian and Albanian, so it matches no lexicon entry and returns
0.0. Measured 9 December 2026 on 45 production mentions: it found
**0 of 6 negative** and 1 of 6 positive. Its 75.6% overall is barely
above the 73.3% that answering "neutral" every time would score,
because three mentions in four genuinely are neutral.

Two things are wrong, and only one is the language:

1. VADER cannot read the text at all.
2. The pipeline calls `score_text(" ".join(snippets), language=...)`
   and never passes the entity. In "X criticised Y", X and Y get the
   same score -- so even a working analyser could not tell the attacker
   from the attacked, which is the one distinction this product sells.

This takes the entity and its context together, and scores how that
entity is portrayed rather than how grim the news is. A town where a
crime happened is neutral; a government accused of defending big
capital is not.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Optional, Sequence

import structlog

from config import settings

logger = structlog.get_logger()

#: Mapped to the float the rest of the product already stores and
#: filters on (`search/engine.py` uses +/-0.05; alerts take a
#: threshold). Three buckets, because a model asked for two decimal
#: places invents precision it does not have.
STANCE_SCORES = {"negative": -0.6, "neutral": 0.0, "positive": 0.6}

SYSTEM = (
    "You assess how a named entity is portrayed in North Macedonian news "
    "coverage. You read Macedonian, Albanian and English. You judge the "
    "portrayal of the named entity only, not whether the news is good or bad."
)

INSTRUCTIONS = """\
For each numbered item, say how the NAMED ENTITY is portrayed in its context.

- `negative` -- the entity is criticised, accused, blamed, or the subject \
of an allegation or a finding against it.
- `positive` -- the entity is praised, credited, or reported as \
succeeding.
- `neutral` -- the entity is simply named: acting, speaking, attending, \
or present. This is the common case and the right answer when in doubt.

Judge the entity, not the story. A town where a crime happened is \
`neutral`. A police force that conducted a raid is `neutral`. A \
minister accused of corruption is `negative`. A party whose claims are \
publicly rejected is `negative`.

Where an article reports one side attacking another, the attacker is \
`neutral` unless the article itself criticises them; the target is \
`negative`.

Return one entry per item, with the same `id`.\
"""

SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "integer"},
                    "stance": {
                        "type": "string",
                        "enum": ["negative", "neutral", "positive"],
                    },
                },
                "required": ["id", "stance"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["items"],
    "additionalProperties": False,
}


@dataclass
class SentimentBatch:
    """Stances by item index, and what the call cost."""

    stances: dict[int, str] = field(default_factory=dict)
    called: bool = False
    ok: bool = False
    reason: str = ""
    input_tokens: int = 0
    output_tokens: int = 0

    def score_for(self, index: int) -> Optional[float]:
        stance = self.stances.get(index)
        return None if stance is None else STANCE_SCORES[stance]

    def report(self) -> dict:
        return {
            "called": self.called, "ok": self.ok, "reason": self.reason,
            "scored": len(self.stances),
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
        }


class LLMSentimentAnalyzer:
    """Fails closed: no switch, no key, no provider means no score."""

    METHOD = "llm"

    def __init__(
        self,
        *,
        enabled: Optional[bool] = None,
        model: Optional[str] = None,
        client: Optional[Any] = None,
    ):
        self.enabled = (
            settings.enable_llm_sentiment if enabled is None else enabled
        )
        self.model = model or settings.llm_sentiment_model
        self.api_key = settings.ai_api_key or settings.anthropic_api_key
        self._client = client

    @property
    def available(self) -> bool:
        if self._client is not None:
            return bool(self.enabled)
        return bool(
            self.enabled
            and self.api_key
            and (settings.ai_provider or "anthropic").strip().lower() == "anthropic"
        )

    def build_prompt(self, items: Sequence[tuple[str, str]]) -> str:
        limit = max(120, int(settings.llm_sentiment_max_chars_per_item))
        lines = []
        for index, (entity, context) in enumerate(items):
            lines.append(
                f"\n[{index}] NAMED ENTITY: {entity}\nCONTEXT: {context[:limit]}"
            )
        return f"{INSTRUCTIONS}\n{''.join(lines)}\n"

    def request_params(self, items: Sequence[tuple[str, str]]) -> dict[str, Any]:
        return {
            "model": self.model,
            "max_tokens": int(settings.llm_sentiment_max_output_tokens),
            "system": SYSTEM,
            "messages": [{"role": "user", "content": self.build_prompt(items)}],
            "output_config": {
                "effort": settings.llm_sentiment_effort,
                "format": {"type": "json_schema", "schema": SCHEMA},
            },
        }

    def score_many(self, items: Sequence[tuple[str, str]]) -> SentimentBatch:
        """One call for every entity in an article, not one call each."""
        if not self.available:
            return SentimentBatch(reason="LLM sentiment is off or unconfigured.")
        items = [(e, c) for e, c in items if (c or "").strip()]
        if not items:
            return SentimentBatch(reason="Nothing to score.")
        if len(items) > int(settings.llm_sentiment_max_items):
            items = items[: int(settings.llm_sentiment_max_items)]

        try:
            response = self._messages().create(**self.request_params(items))
        except Exception as exc:
            logger.warning("llm_sentiment_call_failed", error=str(exc))
            return SentimentBatch(called=True, reason=f"{type(exc).__name__}: {exc}")

        raw = "".join(
            block.text for block in response.content
            if getattr(block, "type", "") == "text"
        ).strip()
        usage = getattr(response, "usage", None)
        batch = SentimentBatch(
            called=True,
            input_tokens=int(getattr(usage, "input_tokens", 0) or 0),
            output_tokens=int(getattr(usage, "output_tokens", 0) or 0),
        )
        return self.parse(raw, expected=len(items), into=batch)

    @classmethod
    def parse(
        cls, raw: str, *, expected: int, into: Optional[SentimentBatch] = None,
    ) -> SentimentBatch:
        """Separate from the call so it is testable and replayable free."""
        batch = into or SentimentBatch(called=True)
        try:
            payload = json.loads(raw)
        except Exception as exc:
            batch.reason = f"Unparseable response: {type(exc).__name__}"
            return batch
        if not isinstance(payload, dict) or not isinstance(payload.get("items"), list):
            batch.reason = "Response had no items array."
            return batch

        for entry in payload["items"]:
            if not isinstance(entry, dict):
                continue
            try:
                index = int(entry.get("id"))
            except (TypeError, ValueError):
                continue
            stance = str(entry.get("stance") or "").strip().casefold()
            # The guard that matters: an index the request never asked
            # about would silently score the wrong entity, and a stance
            # outside the three would store an unfilterable value.
            if not (0 <= index < expected) or stance not in STANCE_SCORES:
                continue
            batch.stances[index] = stance

        batch.ok = True
        return batch

    def _messages(self):
        if self._client is not None:
            return self._client.messages
        import anthropic

        return anthropic.Anthropic(
            api_key=self.api_key,
            timeout=settings.ai_timeout_seconds,
        ).messages
