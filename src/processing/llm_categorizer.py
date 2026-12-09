"""The article's category, from a model that can read the article.

The shipped categoriser is a TF-IDF/Naive-Bayes model trained on labels
produced by an English keyword list, applied to a corpus that is 99.6%
Macedonian and Albanian. Measured 9 December 2026 on 40 random
production articles it scored 3/40 -- chance, for ten categories --
while reporting 0.71 to 0.95 confidence. It calls 65% of Macedonian
"sports" and 76% of Albanian "tech", and had found 25 political
articles in 11,433 for a product that exists to watch politics.

This asks the model that is already reading every article for entity
extraction. It is a separate call rather than an extra field on that
one, deliberately: the entity prompt is measured and cached, and
widening it would invalidate both. The call is small -- the headline
and the opening of the article, because news is written lede-first and
the category is settled in the first paragraph.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional

import structlog

from config import settings

logger = structlog.get_logger()

#: The ten the rest of the product already uses. The model is given
#: these and nothing else, so it cannot invent an eleventh.
CATEGORIES = (
    "politics", "economy", "society", "crime", "world",
    "sports", "culture", "tech", "health", "environment",
)

SYSTEM = (
    "You classify North Macedonian news articles for a media monitoring "
    "product. You read Macedonian, Albanian and English. Answer with one "
    "category from the list and nothing else."
)

INSTRUCTIONS = f"""\
Choose the ONE category that best describes what this article is about.

{chr(10).join(f"- {name}" for name in CATEGORIES)}

Guidance that matters for this corpus:
- Party statements, ministers, parliament, elections, tenders disputed \
between parties, and accusations between politicians are `politics`, \
even when the subject is money or a court case.
- A crime story is `crime` when the article is about the offence or the \
prosecution. It is `politics` when the article is about a politician \
attacking or defending someone over it.
- `world` is for events outside North Macedonia with no domestic actor.
- Entertainment, film, music, celebrity and lifestyle are `culture`.
- `sports` means a match, a team, an athlete or a competition. A \
footballer's hotel investment is not sports.

Return the category and a confidence between 0 and 1.\
"""

SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "category": {"type": "string", "enum": list(CATEGORIES)},
        "confidence": {"type": "number"},
    },
    "required": ["category", "confidence"],
    "additionalProperties": False,
}


@dataclass
class LLMCategory:
    """What one classification call produced, and what it cost."""

    category: str = ""
    confidence: float = 0.0
    called: bool = False
    ok: bool = False
    reason: str = ""
    input_tokens: int = 0
    output_tokens: int = 0

    def report(self) -> dict:
        return {
            "called": self.called, "ok": self.ok, "reason": self.reason,
            "category": self.category, "confidence": self.confidence,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
        }


class LLMCategorizer:
    """Fails closed: no switch, no key, no provider means no answer."""

    METHOD = "llm"

    def __init__(
        self,
        *,
        enabled: Optional[bool] = None,
        model: Optional[str] = None,
        client: Optional[Any] = None,
    ):
        self.enabled = (
            settings.enable_llm_categorizer if enabled is None else enabled
        )
        self.model = model or settings.llm_categorizer_model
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

    def build_prompt(self, title: str, text: str) -> str:
        limit = max(200, int(settings.llm_categorizer_max_chars))
        return (
            f"{INSTRUCTIONS}\n\nHEADLINE\n{title}\n\nARTICLE\n{text[:limit]}\n"
        )

    def request_params(self, title: str, text: str) -> dict[str, Any]:
        return {
            "model": self.model,
            "max_tokens": 200,
            "system": SYSTEM,
            "messages": [
                {"role": "user", "content": self.build_prompt(title, text)}
            ],
            "output_config": {
                "effort": settings.llm_categorizer_effort,
                "format": {"type": "json_schema", "schema": SCHEMA},
            },
        }

    def classify(self, title: str, text: str) -> LLMCategory:
        if not self.available:
            return LLMCategory(reason="LLM categorisation is off or unconfigured.")
        if not (title or "").strip() and len((text or "").strip()) < 20:
            return LLMCategory(reason="Nothing to classify.")

        try:
            response = self._messages().create(**self.request_params(title, text))
        except Exception as exc:
            logger.warning("llm_category_call_failed", error=str(exc), model=self.model)
            return LLMCategory(called=True, reason=f"{type(exc).__name__}: {exc}")

        raw = "".join(
            block.text for block in response.content
            if getattr(block, "type", "") == "text"
        ).strip()
        usage = getattr(response, "usage", None)
        result = LLMCategory(
            called=True,
            input_tokens=int(getattr(usage, "input_tokens", 0) or 0),
            output_tokens=int(getattr(usage, "output_tokens", 0) or 0),
        )
        return self.parse(raw, into=result)

    @classmethod
    def parse(cls, raw: str, *, into: Optional[LLMCategory] = None) -> LLMCategory:
        """Separate from the call so it can be tested and replayed free."""
        import json

        result = into or LLMCategory(called=True)
        try:
            payload = json.loads(raw)
        except Exception as exc:
            result.reason = f"Unparseable response: {type(exc).__name__}"
            return result
        if not isinstance(payload, dict):
            result.reason = "Response was not an object."
            return result
        category = str(payload.get("category") or "").strip().casefold()
        if category not in CATEGORIES:
            # The guard that matters: a category the product does not
            # have is worse than no category, because everything
            # downstream filters on these ten names.
            result.reason = f"Category not in the taxonomy: {category!r}"
            return result
        try:
            confidence = float(payload.get("confidence"))
        except (TypeError, ValueError):
            confidence = 0.0
        result.category = category
        result.confidence = min(1.0, max(0.0, confidence))
        result.ok = True
        return result

    def _messages(self):
        if self._client is not None:
            return self._client.messages
        import anthropic

        return anthropic.Anthropic(
            api_key=self.api_key,
            timeout=settings.ai_timeout_seconds,
        ).messages
