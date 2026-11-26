"""Entity candidates from a language model, checked back against the article.

Why this exists
---------------
The local models the extractor has are measurably poor on Macedonian.
``xx_ent_wiki_sm`` labels Мицкоски and Ковачевски as LOC, misses
Јанкулоски entirely, and clips Доневска to a surname -- the measurements
are in ``docs/DEMO_FINDINGS.md`` §3. Everyone outside the 192 curated
names in the registry is therefore either missed or mistyped, and the
attack pipeline, which needs an attacker and a target, has nothing to
work with.

What this does NOT do
---------------------
It does not publish anything. A name from this module arrives with the
same ``model_discovery_requires_review`` reason spaCy's and GLiNER's
candidates carry, so it reaches a client only after a human approves it.
The publication gate is unchanged; this widens what reaches the queue.

The hallucination guard
-----------------------
A model asked for names will, occasionally, write one that is not in the
article. Every returned entity must carry a verbatim span, and that span
must be found in the text before the entity is admitted -- searched for
here rather than taken from offsets the model reports, because models
are reliably wrong about character offsets and reliably right about what
they just read. An entity whose span is absent is dropped and counted,
never repaired: a near-miss is the most likely shape of an invention.
"""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any, Optional

import structlog

from config import settings

logger = structlog.get_logger()

#: The three types the rest of the pipeline knows how to store. "event"
#: exists in the spaCy label map but nothing downstream reads it, so
#: asking a paid model for it would be buying rows nobody queries.
ENTITY_TYPES = ("person", "organization", "location")

#: Hard ceiling on what one article may contribute, so a pathological
#: page (a results table, a list of candidates) cannot fill the review
#: queue by itself.
MAX_ENTITIES_PER_ARTICLE = 60

SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "entities": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "name": {
                        "type": "string",
                        "description": (
                            "The name in its base (nominative) form, as it "
                            "would appear in a register of names."
                        ),
                    },
                    "type": {"type": "string", "enum": list(ENTITY_TYPES)},
                    "span": {
                        "type": "string",
                        "description": (
                            "One occurrence of this entity copied verbatim "
                            "from the article, character for character."
                        ),
                    },
                },
                "required": ["name", "type", "span"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["entities"],
    "additionalProperties": False,
}

SYSTEM = (
    "You index Balkan news for a political monitoring service. You list "
    "the named people, organisations, and places an article mentions. You "
    "never add a name the article does not contain."
)

INSTRUCTIONS = """\
List every named person, organisation, and place this article mentions.

RULES
- Only names that appear in the article. Never add one from your own knowledge.
- "name" is the base (nominative) form. Macedonian and Albanian inflect \
names: if the article says "на Мицкоски" or "Мицкоски изјави", the name is \
"Христијан Мицкоски" when the article gives the first name anywhere, and \
"Мицкоски" when it does not. Do not invent a first name.
- "span" must be copied from the article exactly as written there, \
including the inflected ending. Copy it; do not retype it from memory.
- A person is an individual human being who is named. A job title alone \
("министерот", "ministri") is not an entity.
- An organisation is a named party, institution, ministry, court, company, \
or public body. A generic reference ("владата", "qeveria", "the government") \
is not an entity; "Владата на Република Северна Македонија" is.
- A place is a named country, city, region, or municipality.
- List each distinct entity once, however many times it is mentioned.
- Return an empty list if the article names nobody and nowhere.\
"""


#: Dollars per million tokens, (input, output). A cost figure is only
#: useful if it is right for the model that was actually called: the
#: configured bulk rates are Haiku's, and reporting them for a run on
#: Opus would understate the bill by a factor of forty in exactly the
#: place -- a pricing decision -- where that matters most.
_PRICES: dict[str, tuple[float, float]] = {
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-opus-5-5": (4.00, 20.00),
}


def price_of(model: Optional[str]) -> tuple[float, float]:
    """Rates for a model, falling back to the configured bulk rates."""
    if model and model in _PRICES:
        return _PRICES[model]
    if model:
        logger.warning(
            "llm_ner_unpriced_model",
            model=model,
            hint="Cost is reported at the configured bulk rates and may be wrong.",
        )
    return float(settings.ai_bulk_input_price), float(settings.ai_bulk_output_price)


@dataclass(frozen=True)
class LLMEntity:
    """One model-proposed entity, already found in the article text."""

    name: str
    entity_type: str
    #: Character offsets of every occurrence of the span, found by
    #: searching the article rather than trusting reported offsets.
    spans: tuple[tuple[int, int], ...]

    @property
    def mention_count(self) -> int:
        return len(self.spans)


@dataclass
class LLMExtraction:
    """What one article's extraction call produced, and what it cost."""

    entities: list[LLMEntity] = field(default_factory=list)
    #: ``(name, type, reason)`` for everything the guards refused.
    dropped: list[tuple[str, str, str]] = field(default_factory=list)
    called: bool = False
    ok: bool = False
    reason: str = ""
    model: Optional[str] = None
    input_tokens: int = 0
    output_tokens: int = 0

    @property
    def cost_usd(self) -> float:
        """What this article cost, at the rates of the model that ran."""
        input_price, output_price = price_of(self.model)
        return (
            self.input_tokens / 1_000_000 * input_price
            + self.output_tokens / 1_000_000 * output_price
        )

    def report(self) -> dict[str, Any]:
        return {
            "called": self.called,
            "ok": self.ok,
            "reason": self.reason,
            "model": self.model,
            "entities": len(self.entities),
            "dropped": len(self.dropped),
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "cost_usd": round(self.cost_usd, 6),
        }


def _normalise_for_search(value: str) -> str:
    """Collapse the differences that are never a hallucination.

    Whitespace and case differ between a span a model copies and the
    article it copied from often enough to matter, and neither
    difference can turn an absent name into a present one. Nothing else
    is forgiven: a changed letter is the symptom this guard exists for.
    """
    folded = unicodedata.normalize("NFC", value)
    return re.sub(r"\s+", " ", folded).strip().casefold()


def find_spans(text: str, span: str, *, limit: int = 50) -> tuple[tuple[int, int], ...]:
    """Every offset pair in ``text`` where ``span`` occurs.

    Searched on the normalised forms so that a copied span differing
    only in whitespace or case still matches, while the offsets returned
    index the original text.
    """
    needle = _normalise_for_search(span)
    if not needle:
        return ()

    # Walk the original text and build the normalised form alongside a
    # map back to original offsets, so a match in normalised space can
    # be reported in the caller's coordinates.
    normalised_chars: list[str] = []
    origin: list[int] = []
    previous_was_space = False
    for index, char in enumerate(unicodedata.normalize("NFC", text)):
        if char.isspace():
            if previous_was_space or not normalised_chars:
                continue
            normalised_chars.append(" ")
            origin.append(index)
            previous_was_space = True
            continue
        previous_was_space = False
        normalised_chars.append(char.casefold())
        origin.append(index)
    haystack = "".join(normalised_chars)

    found: list[tuple[int, int]] = []
    cursor = 0
    while len(found) < limit:
        position = haystack.find(needle, cursor)
        if position < 0:
            break
        start = origin[position]
        last = origin[position + len(needle) - 1]
        found.append((start, last + 1))
        cursor = position + len(needle)
    return tuple(found)


class LLMEntityExtractor:
    """Ask a model for the names in an article; keep only the ones that are there."""

    PROVENANCE = "llm_ner"

    def __init__(
        self,
        *,
        enabled: Optional[bool] = None,
        model: Optional[str] = None,
        client: Optional[Any] = None,
    ):
        self.enabled = settings.enable_llm_ner if enabled is None else enabled
        self.model = model or settings.llm_ner_model
        self.api_key = settings.ai_api_key or settings.anthropic_api_key
        self._client = client

    @property
    def available(self) -> bool:
        """Fail closed: no switch, no key, no provider means no candidates."""
        if self._client is not None:
            return bool(self.enabled)
        return bool(
            self.enabled
            and self.api_key
            and (settings.ai_provider or "anthropic").strip().lower() == "anthropic"
        )

    @staticmethod
    def build_prompt(text: str, *, language: str = "") -> str:
        language_line = f"\nARTICLE LANGUAGE: {language}\n" if language else "\n"
        return (
            f"{INSTRUCTIONS}\n{language_line}\nARTICLE\n"
            f"{text[: max(500, int(settings.llm_ner_max_chars))]}\n"
        )

    def request_params(self, text: str, *, language: str = "") -> dict[str, Any]:
        """One request body, whether it is sent now or inside a batch."""
        return {
            "model": self.model,
            "max_tokens": int(settings.llm_ner_max_output_tokens),
            "system": SYSTEM,
            "messages": [
                {"role": "user", "content": self.build_prompt(text, language=language)}
            ],
            # Listing the names in a page of text is not a reasoning
            # problem, and thinking tokens bill as output on every
            # ingested article.
            "output_config": {
                "effort": settings.llm_ner_effort,
                "format": {"type": "json_schema", "schema": SCHEMA},
            },
        }

    def extract(self, text: str, *, language: str = "") -> LLMExtraction:
        if not self.available:
            return LLMExtraction(reason="LLM entity extraction is off or unconfigured.")
        if not text or len(text.strip()) < 20:
            return LLMExtraction(reason="Article too short to extract from.")

        try:
            response = self._messages().create(
                **self.request_params(text, language=language)
            )
        except Exception as exc:
            logger.warning("llm_ner_call_failed", error=str(exc), model=self.model)
            return LLMExtraction(
                called=True, model=self.model,
                reason=f"{type(exc).__name__}: {exc}",
            )

        raw = "".join(
            block.text for block in response.content
            if getattr(block, "type", "") == "text"
        ).strip()
        usage = getattr(response, "usage", None)
        extraction = LLMExtraction(
            called=True,
            model=self.model,
            input_tokens=int(getattr(usage, "input_tokens", 0) or 0),
            output_tokens=int(getattr(usage, "output_tokens", 0) or 0),
        )
        return self.parse(raw, text, into=extraction)

    @classmethod
    def parse(
        cls, raw: str, text: str, *, into: Optional[LLMExtraction] = None,
    ) -> LLMExtraction:
        """Validate one response against the article it was asked about.

        Separate from the call so the guards can be tested, and the eval
        replayed, without spending anything.
        """
        extraction = into or LLMExtraction(called=True)
        try:
            payload = json.loads(raw)
        except Exception as exc:
            extraction.reason = f"Unparseable response: {type(exc).__name__}"
            return extraction
        if not isinstance(payload, dict) or not isinstance(payload.get("entities"), list):
            extraction.reason = "Response had no entities array."
            return extraction

        seen: set[tuple[str, str]] = set()
        for item in payload["entities"][:MAX_ENTITIES_PER_ARTICLE]:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or "").strip()
            entity_type = str(item.get("type") or "").strip().casefold()
            span = str(item.get("span") or "").strip()
            if not name:
                extraction.dropped.append((span or "?", entity_type, "empty_name"))
                continue
            if entity_type not in ENTITY_TYPES:
                extraction.dropped.append((name, entity_type, "unknown_type"))
                continue
            if not span:
                extraction.dropped.append((name, entity_type, "no_span"))
                continue
            spans = find_spans(text, span)
            if not spans:
                # The guard that matters: the model wrote a name the
                # article does not contain.
                extraction.dropped.append((name, entity_type, "span_not_in_text"))
                continue
            identity = (_normalise_for_search(name), entity_type)
            if identity in seen:
                continue
            seen.add(identity)
            extraction.entities.append(
                LLMEntity(name=name, entity_type=entity_type, spans=spans)
            )

        extraction.ok = True
        if extraction.dropped:
            logger.info(
                "llm_ner_dropped_candidates",
                dropped=len(extraction.dropped),
                kept=len(extraction.entities),
                reasons=sorted({reason for _, _, reason in extraction.dropped}),
            )
        return extraction

    def _messages(self):
        if self._client is not None:
            return self._client.messages
        import anthropic

        return anthropic.Anthropic(
            api_key=self.api_key,
            timeout=settings.ai_timeout_seconds,
        ).messages
