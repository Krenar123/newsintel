"""Provider-neutral, fail-closed AI generation over supplied evidence."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any, Optional

import structlog

from config import settings
from src.i18n import language_name

logger = structlog.get_logger()

_CITATION_RE = re.compile(r"\[([SL]\d+)\]")


@dataclass
class GroundedGeneration:
    """Validated generation result with an auditable provider state."""

    accepted: bool
    payload: dict[str, Any] = field(default_factory=dict)
    provider: str = "local"
    model: Optional[str] = None
    reason: str = ""

    def metadata(self) -> dict[str, Any]:
        return {
            "mode": "ai" if self.accepted else "local",
            "provider": self.provider,
            "model": self.model,
            "grounding_validated": self.accepted,
            "reason": self.reason,
        }


class GroundedAI:
    """Call a configured model and reject output that escapes supplied evidence."""

    def __init__(
        self,
        enabled: Optional[bool] = None,
        provider: Optional[str] = None,
        api_key: Optional[str] = None,
        model: Optional[str] = None,
    ):
        self.enabled = settings.enable_ai_intelligence if enabled is None else enabled
        self.provider = (provider or settings.ai_provider or "anthropic").strip().lower()
        self.api_key = api_key or settings.ai_api_key or settings.anthropic_api_key
        # Client-facing generation is worth a stronger model than the
        # per-article summaries, which run on every ingested article.
        self.model = model or settings.ai_response_model or settings.ai_model
        self.bulk_model = model or settings.ai_model

    @property
    def available(self) -> bool:
        return bool(self.enabled and self.api_key and self.provider == "anthropic")

    @staticmethod
    def build_prompt(
        task: str,
        instructions: str,
        evidence: list[dict[str, Any]],
        history: Optional[list[dict[str, str]]] = None,
    ) -> str:
        """The grounding contract and the evidence, as one prompt.

        Shared so a batched summary is asked for in exactly the same
        words as a live one.
        """
        evidence_json = json.dumps(evidence[:16], ensure_ascii=False, default=str)
        history_json = json.dumps((history or [])[-8:], ensure_ascii=False, default=str)
        return f"""
TASK
{task}

INSTRUCTIONS
{instructions}

STRICT GROUNDING CONTRACT
- Use only the EVIDENCE below. Never use memory, outside knowledge, or assumptions.
- Every factual sentence in answer and summary must end with one or more labels such as [S1] or [L1].
- Recommendations must be clearly phrased as recommendations, not facts.
- Do not convert an allegation into a fact.
- A legal reference marked for review is only a research lead, never legal advice.
- If evidence is insufficient, say so explicitly and cite the evidence showing the limitation.
- Return JSON only with: answer, summary, suggested_actions, claims.
- claims is an array of objects with text, citation_labels, and evidence_quotes.
- evidence_quotes is an array of objects with label and quote. Each quote must be a
  short exact substring copied from that labeled evidence item.

CONVERSATION HISTORY
{history_json}

EVIDENCE
{evidence_json}
""".strip()

    def generate_json(
        self,
        *,
        task: str,
        instructions: str,
        evidence: list[dict[str, Any]],
        history: Optional[list[dict[str, str]]] = None,
        max_tokens: Optional[int] = None,
        model: Optional[str] = None,
        effort: Optional[str] = None,
    ) -> GroundedGeneration:
        model = model or self.model
        if not self.available:
            return GroundedGeneration(
                accepted=False,
                provider=self.provider,
                model=model,
                reason="AI is disabled or no supported provider key is configured.",
            )

        allowed_labels = {
            str(item.get("label"))
            for item in evidence
            if item.get("label")
        }
        if not allowed_labels:
            return GroundedGeneration(
                accepted=False,
                provider=self.provider,
                model=model,
                reason="No labeled evidence was available.",
            )

        prompt = self.build_prompt(task, instructions, evidence, history)

        try:
            raw = self._call_anthropic(
                prompt, max_tokens=max_tokens, model=model, effort=effort,
            )
            payload = _parse_json_object(raw)
        except Exception as exc:
            logger.warning("grounded_ai_call_failed", provider=self.provider, error=str(exc))
            return GroundedGeneration(
                accepted=False,
                provider=self.provider,
                model=model,
                reason=f"Provider call failed: {type(exc).__name__}",
            )

        return self._validated(payload, allowed_labels, evidence, model)

    def _validated(
        self,
        payload: dict[str, Any],
        allowed_labels: set[str],
        evidence: list[dict[str, Any]],
        model: Optional[str],
    ) -> GroundedGeneration:
        """The grounding contract, applied to one parsed payload.

        Lifted out of generate_json so the batch path runs exactly
        these checks. A second copy would be a second answer to "is
        this grounded", and the cheaper path is not the one that
        should get the weaker one.
        """
        error = _validate_payload(payload, allowed_labels)
        if not error and settings.ai_grounding_required:
            error = _validate_evidence_support(payload, evidence)
        if error:
            logger.warning("grounded_ai_rejected", provider=self.provider, reason=error)
            return GroundedGeneration(
                accepted=False,
                provider=self.provider,
                model=model,
                reason=error,
            )
        return GroundedGeneration(
            accepted=True,
            payload=payload,
            provider=self.provider,
            model=model,
            reason="All generated factual text and claims reference supplied evidence labels.",
        )

    @staticmethod
    def summary_request(
        *, title: str, text: str, output_language: str, sentence_count: int,
    ) -> dict[str, Any]:
        """The one definition of a summary call, for live and batch alike."""
        return {
            "task": (
                f"Summarize the article in {sentence_count} concise sentences "
                f"in {output_language}."
            ),
            "instructions": (
                "Cover who, what, when, where, and why only when present. "
                "Use neutral wording. The answer and summary may be identical."
            ),
            "evidence": [{
                "label": "S1",
                "title": title,
                "content": text[:settings.ai_summary_input_chars],
            }],
            "max_tokens": 600,
        }

    def summarize_article(
        self,
        *,
        title: str,
        text: str,
        output_language: str,
        sentence_count: int,
    ) -> GroundedGeneration:
        request = self.summary_request(
            title=title, text=text, output_language=output_language,
            sentence_count=sentence_count,
        )
        return self.generate_json(
            model=self.bulk_model,
            # Summarising an article is not a reasoning problem, and
            # thinking tokens bill as output. Every ingested article
            # pays for this one, so it runs at the bottom of the
            # effort range.
            effort=settings.ai_bulk_effort,
            **request,
        )

    def submit_summary_batch(self, items: list[dict[str, Any]]) -> str:
        """Send many summaries as one batch and return its id.

        A backfill is not waiting on any of these, which is the whole
        case for the Batch API: the same model, the same prompt, the
        same grounding contract, at half the price. Each request
        carries the article id as its custom_id because results come
        back in no particular order.
        """
        if not self.available:
            raise RuntimeError("AI is disabled or no supported provider key is configured.")
        requests = []
        for item in items:
            request = self.summary_request(
                title=item["title"], text=item["text"],
                output_language=item["output_language"],
                sentence_count=item["sentence_count"],
            )
            prompt = self.build_prompt(
                request["task"], request["instructions"], request["evidence"],
            )
            requests.append({
                "custom_id": str(item["custom_id"]),
                "params": self._message_params(
                    prompt, request["max_tokens"], self.bulk_model,
                    settings.ai_bulk_effort,
                ),
            })
        batch = self._client().messages.batches.create(requests=requests)
        logger.info("summary_batch_submitted", batch_id=batch.id, count=len(requests))
        return batch.id

    def batch_status(self, batch_id: str) -> str:
        return self._client().messages.batches.retrieve(batch_id).processing_status

    def collect_summary_batch(
        self, batch_id: str, items: list[dict[str, Any]],
    ) -> dict[str, GroundedGeneration]:
        """Validate a finished batch against the evidence each item was given.

        The contract is applied here, not on submission, so a batched
        summary is held to exactly what a live one is held to. An
        article whose result fails it is simply not accepted, and the
        caller keeps its extractive summary.
        """
        by_id = {str(item["custom_id"]): item for item in items}
        results: dict[str, GroundedGeneration] = {}
        for entry in self._client().messages.batches.results(batch_id):
            custom_id = str(entry.custom_id)
            item = by_id.get(custom_id)
            if item is None:
                logger.warning("summary_batch_unknown_id", custom_id=custom_id)
                continue
            if entry.result.type != "succeeded":
                results[custom_id] = GroundedGeneration(
                    accepted=False, provider=self.provider, model=self.bulk_model,
                    reason=f"Batch result {entry.result.type}.",
                )
                continue
            request = self.summary_request(
                title=item["title"], text=item["text"],
                output_language=item["output_language"],
                sentence_count=item["sentence_count"],
            )
            evidence = request["evidence"]
            allowed = {str(row.get("label")) for row in evidence if row.get("label")}
            raw = "".join(
                block.text for block in entry.result.message.content
                if getattr(block, "type", "") == "text"
            ).strip()
            try:
                payload = _parse_json_object(raw)
            except Exception as exc:
                results[custom_id] = GroundedGeneration(
                    accepted=False, provider=self.provider, model=self.bulk_model,
                    reason=f"Unparseable batch response: {type(exc).__name__}",
                )
                continue
            results[custom_id] = self._validated(
                payload, allowed, evidence, self.bulk_model,
            )
        return results

    SYSTEM = (
        "You are the NewsIntel evidence editor. Never add facts outside the "
        "provided evidence and always obey the citation contract."
    )

    def _message_params(
        self, prompt: str, max_tokens: Optional[int], model: Optional[str],
        effort: Optional[str],
    ) -> dict[str, Any]:
        """One request body, whether it is sent now or in a batch."""
        params: dict[str, Any] = {
            "model": model or self.model,
            "max_tokens": max_tokens or settings.ai_max_output_tokens,
            "system": self.SYSTEM,
            "messages": [{"role": "user", "content": prompt}],
        }
        if effort:
            params["output_config"] = {"effort": effort}
        return params

    def _client(self):
        import anthropic

        return anthropic.Anthropic(
            api_key=self.api_key,
            timeout=settings.ai_timeout_seconds,
        )

    def _call_anthropic(
        self, prompt: str, max_tokens: Optional[int], model: Optional[str] = None,
        effort: Optional[str] = None,
    ) -> str:
        response = self._client().messages.create(
            **self._message_params(prompt, max_tokens, model, effort)
        )
        return "".join(
            block.text
            for block in response.content
            if getattr(block, "type", "") == "text"
        ).strip()


def _parse_json_object(raw: str) -> dict[str, Any]:
    text = raw.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\s*```$", "", text)
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("Provider did not return a JSON object")
    parsed = json.loads(text[start:end + 1])
    if not isinstance(parsed, dict):
        raise ValueError("Provider response was not an object")
    return parsed


def _validate_payload(payload: dict[str, Any], allowed_labels: set[str]) -> str:
    answer = str(payload.get("answer") or "").strip()
    summary = str(payload.get("summary") or "").strip()
    claims = payload.get("claims")
    if not answer or not summary or not isinstance(claims, list):
        return "Required grounded fields were missing."
    for field_name, value in (("answer", answer), ("summary", summary)):
        if _invalid_cited_sentences(value, allowed_labels):
            return f"{field_name} contains factual text without valid citations."
    for claim in claims:
        if not isinstance(claim, dict) or not str(claim.get("text") or "").strip():
            return "A generated claim was malformed."
        labels = claim.get("citation_labels")
        if not isinstance(labels, list) or not labels:
            return "A generated claim had no citation."
        if any(str(label) not in allowed_labels for label in labels):
            return "A generated claim referenced evidence outside the permitted pack."
    actions = payload.get("suggested_actions", [])
    if not isinstance(actions, list):
        return "Suggested actions were malformed."
    payload["suggested_actions"] = [str(item).strip() for item in actions if str(item).strip()][:8]
    payload["claims"] = claims[:12]
    return ""


def _invalid_cited_sentences(text: str, allowed_labels: set[str]) -> list[str]:
    parts = [
        item.strip()
        for item in re.split(
            r"(?<=\])\s+|(?<=[.!?])\s+(?!\[[SL]\d+\])|\n+",
            text,
        )
        if item.strip()
    ]
    return [
        part
        for part in parts
        if not (set(_CITATION_RE.findall(part))
                and set(_CITATION_RE.findall(part)).issubset(allowed_labels))
    ]


def _validate_evidence_support(
    payload: dict[str, Any],
    evidence: list[dict[str, Any]],
) -> str:
    """Require exact source excerpts and lexical support for every generated claim."""
    evidence_by_label = {
        str(item.get("label")): _evidence_blob(item)
        for item in evidence
        if item.get("label")
    }
    claims = payload.get("claims") or []
    validated_claims: list[tuple[str, set[str]]] = []

    for claim in claims:
        claim_text = str(claim.get("text") or "").strip()
        labels = {str(label) for label in claim.get("citation_labels") or []}
        quotes = claim.get("evidence_quotes")
        if not isinstance(quotes, list) or not quotes:
            return "A generated claim had no exact evidence quote."

        quote_tokens: set[str] = set()
        quote_labels: set[str] = set()
        for quote_item in quotes:
            if not isinstance(quote_item, dict):
                return "A generated evidence quote was malformed."
            label = str(quote_item.get("label") or "")
            quote = _normalize_text(str(quote_item.get("quote") or ""))
            if label not in labels or label not in evidence_by_label:
                return "A generated evidence quote referenced the wrong source."
            if len(quote) < 12 or quote not in evidence_by_label[label]:
                return "A generated evidence quote was not found in the supplied source."
            quote_labels.add(label)
            quote_tokens.update(_content_tokens(quote))

        if not labels.issubset(quote_labels):
            return "A generated claim did not quote every cited source."
        claim_tokens = _content_tokens(claim_text)
        if claim_tokens and _overlap_ratio(claim_tokens, quote_tokens) < 0.35:
            return "A generated claim was not sufficiently supported by its exact quote."
        validated_claims.append((claim_text, labels))

    for field_name in ("answer", "summary"):
        for sentence in _cited_sentences(str(payload.get(field_name) or "")):
            labels = set(_CITATION_RE.findall(sentence))
            sentence_tokens = _content_tokens(_CITATION_RE.sub("", sentence))
            if not sentence_tokens:
                continue
            related = [
                _content_tokens(claim_text)
                for claim_text, claim_labels in validated_claims
                if labels.intersection(claim_labels)
            ]
            if not related or max(
                (_overlap_ratio(sentence_tokens, tokens) for tokens in related),
                default=0.0,
            ) < 0.18:
                return f"{field_name} contains wording not tied to a validated claim."
    return ""


def _evidence_blob(item: dict[str, Any]) -> str:
    values = []
    for key, value in item.items():
        if key in {"label", "url", "source_url"} or value is None:
            continue
        if isinstance(value, (dict, list)):
            values.append(json.dumps(value, ensure_ascii=False, default=str))
        else:
            values.append(str(value))
    return _normalize_text(" ".join(values))


def _normalize_text(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip().casefold()


def _content_tokens(value: str) -> set[str]:
    stopwords = {
        "the", "and", "for", "that", "this", "with", "from", "was", "were",
        "are", "has", "have", "had", "until",
        "ова", "тоа", "овој", "кој", "која", "што", "беше", "има", "од", "со", "за",
        "dhe", "për", "per", "nga", "ishte", "është", "eshte", "kjo", "ajo",
    }
    return {
        token
        for token in re.findall(r"[\w\u0400-\u04ff]+", value.casefold(), flags=re.UNICODE)
        if len(token) >= 3 and token not in stopwords
    }


def _overlap_ratio(left: set[str], right: set[str]) -> float:
    return len(left.intersection(right)) / max(1, len(left))


def _cited_sentences(value: str) -> list[str]:
    return [
        item.strip()
        for item in re.split(r"(?<=\])\s+|\n+", value)
        if item.strip()
    ]


def output_language_instruction(language: str) -> str:
    """Ask for the client's own language; quotes stay in the source language."""
    name = language_name(language)
    return (
        f"Write answer and summary in {name}. "
        "Quote evidence in the language of the source, never translated."
    )

def grounded_work_product_generation(
    *,
    task: str,
    instructions: str,
    citation_pack: list[dict],
    legal_context: list[dict],
    language: str = "en",
):
    """Generate optional work-product wording from the same labeled evidence pack."""
    instructions = f"{instructions} {output_language_instruction(language)}".strip()
    evidence = [
        {
            "label": item.get("label"),
            "kind": "news_report",
            "source_name": item.get("source_name"),
            "title": item.get("title"),
            "claim": item.get("claim"),
            "published_at": item.get("published_at"),
            "url": item.get("url"),
            "reliability_score": item.get("reliability_score"),
        }
        for item in citation_pack
    ]
    evidence.extend({
        "label": item.get("label") or f"L{index}",
        "kind": "legal_research_reference",
        "title": item.get("title"),
        "guidance": item.get("guidance"),
        "legal_basis_status": item.get("legal_basis_status"),
        "requires_lawyer_review": item.get("requires_lawyer_review", True),
        "source_url": item.get("source_url"),
    } for index, item in enumerate(legal_context, start=1))
    return GroundedAI().generate_json(
        task=task,
        instructions=instructions,
        evidence=evidence,
    )
