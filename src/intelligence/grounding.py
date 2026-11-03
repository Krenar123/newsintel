"""Packaging evidence so that every claim can be traced back to a source.

This is the layer the response pack, the party briefing and the client
chat all stand on, and the reason the product can promise that nothing
reaches a client without a citation behind it. The evidence brief says
what the sources actually said, the citation pack gives each one a label
the drafts quote by, the claim-support matrix records how many sources
back each claim, and the grounding contract states in one place what the
output is allowed to assert.

It reads articles and returns dictionaries. No database session, no HTTP,
no model call -- the strength of a claim must not depend on whether an AI
provider happened to be configured.
"""

import datetime
import re
from typing import Optional

from src.intelligence.verification import (
    INDEPENDENT_GAP_MINUTES,
    independently_carried,
)
from src.models.database import Article
from src.search.terms import briefing_terms


def build_evidence_brief(articles: list[Article], limit: int = 6) -> list[dict]:
    """Create short, source-backed facts without adding claims beyond stored articles."""
    evidence = []
    for article in articles[:limit]:
        article_date = article.published_at or article.fetched_at or article.ingested_at
        source = article.source
        evidence.append({
            "article_id": article.id,
            "claim": article.title,
            "source_name": source.name if source else "Unknown",
            "source_type": source.source_type if source else "unknown",
            "reliability_score": source.reliability_score if source else None,
            "published_at": article_date.isoformat() if article_date else None,
            "url": article.url,
            "use_in_briefing": (
                "Use as a sourced article title or reported development. "
                "Do not expand it into a legal/factual conclusion without the article text and official documents."
            ),
        })
    return evidence


def _as_moment(value) -> Optional[datetime.datetime]:
    if not value:
        return None
    if isinstance(value, datetime.datetime):
        return value
    try:
        return datetime.datetime.fromisoformat(str(value).replace("Z", ""))
    except ValueError:
        return None


def _corroboration(citations: list[dict]) -> None:
    """Mark the cited sources that may be one story rather than several.

    A list of citations reads as a count of sources. Where several
    outlets published within the hour of each other it is one story
    reaching several desks, and counting them overcounts -- for a
    journalist about to repeat it and for a figure deciding how
    worried to be.

    Bursts are found anywhere in the list, not measured from its
    earliest item. A citation pack spans weeks, so anchoring to the
    first article put a genuine seventeen-minute burst three hours
    later into the same bucket as everything else and hid exactly the
    thing this looks for.

    What it still does not say is that a later article confirms an
    earlier one. Across weeks and several distinct allegations, an
    article two days after another is as likely to be a separate
    development as a second check, and timing cannot tell those apart.
    Only simultaneity is a finding here; the verification desk draws
    the stronger conclusion, and it can, because it works inside one
    story cluster.

    The timing rule lives in verification.py and is imported rather
    than restated, because two copies of a threshold drift.
    """
    dated = [
        (item, moment)
        for item, moment in ((item, _as_moment(item.get("published_at"))) for item in citations)
        if moment
    ]
    for item in citations:
        item["corroboration"] = "unknown"
    if not dated:
        return

    gap = datetime.timedelta(minutes=INDEPENDENT_GAP_MINUTES)
    dated.sort(key=lambda pair: pair[1])
    burst: list[tuple[dict, datetime.datetime]] = []

    def close(group):
        if not group:
            return
        outlets = {item.get("source_name") for item, _ in group}
        if len(group) < 2 or len(outlets) < 2:
            for item, _ in group:
                item["corroboration"] = "standalone"
            return
        group[0][0]["corroboration"] = "first_report"
        for item, _ in group[1:]:
            item["corroboration"] = "same_moment"

    for pair in dated:
        if burst and pair[1] - burst[-1][1] > gap:
            close(burst)
            burst = []
        burst.append(pair)
    close(burst)


CORROBORATION_USE = {
    "first_report": (
        "The earliest of several outlets that published within "
        f"{INDEPENDENT_GAP_MINUTES} minutes of each other."
    ),
    "same_moment": (
        f"Published within {INDEPENDENT_GAP_MINUTES} minutes of another outlet's "
        "report, so it may be the same copy rather than a second check."
    ),
    "standalone": (
        "No other cited outlet published alongside it. Whether anything here "
        "confirms it is a question the timing does not answer."
    ),
    "unknown": "No publication time stored, so this cannot be judged.",
}


def build_citation_pack(evidence_brief: list[dict]) -> list[dict]:
    """Turn evidence items into explicit citation-ready references."""
    citations = []
    for index, item in enumerate(evidence_brief, start=1):
        label = f"S{index}"
        citations.append({
            "label": label,
            "inline": f"[{label}] {item.get('source_name', 'Unknown')} - {item.get('claim', 'Source item')}",
            "article_id": item.get("article_id"),
            "claim": item.get("claim"),
            "source_name": item.get("source_name"),
            "source_type": item.get("source_type"),
            "reliability_score": item.get("reliability_score"),
            "published_at": item.get("published_at"),
            "url": item.get("url"),
            "safe_use": (
                f"Use [{label}] only for what this source reports. "
                "Do not turn it into a proven fact, legal conclusion, or accusation without independent verification."
            ),
        })
    _corroboration(citations)
    for citation in citations:
        citation["safe_use"] += " " + CORROBORATION_USE[citation["corroboration"]]
    return citations


# The briefing builds extra claims out of form fields and labels them so
# the matcher knows where each came from. The label is scaffolding, not
# something the party said, and printing it back at them reads as though
# the product is quoting them to themselves. Every presenter below uses
# display_claim for that reason.
CLAIM_LABEL_PREFIXES = (
    "Entity to mention: ",
    "Opponent/claim to address: ",
)


def display_claim(claim: str) -> str:
    """The claim without the label the briefing attached to it."""
    for prefix in CLAIM_LABEL_PREFIXES:
        if claim.startswith(prefix):
            return claim[len(prefix):]
    return claim


def build_claim_support_matrix(
    topic: str,
    requirements: Optional[str],
    articles: list[Article],
    legal_context: list[dict],
    extra_claims: Optional[list[str]] = None,
) -> list[dict]:
    """Classify requested claims against stored evidence without inferring truth."""
    claims = _candidate_claims(topic, requirements, extra_claims or [])
    official_legal_refs = [
        item for item in legal_context
        if item.get("status") in {"official", "lawyer_verified"}
    ]
    rows = []
    for claim in claims:
        terms = briefing_terms(claim, None)
        support = []
        for article in articles:
            text_value = f"{article.title} {article.content or ''} {article.search_text or ''}".lower()
            if any(term.lower() in text_value for term in terms):
                support.append(article)

        source_count = len({article.source_id for article in support})
        legal_trigger = claim_has_legal_trigger(claim)
        if not support:
            status = "unsupported_by_current_data"
            safe_use = "Do not present this as fact from the database; say more evidence is needed or broaden the search."
        elif legal_trigger and not official_legal_refs:
            status = "legal_review_required"
            safe_use = "Use only as a question or legal-review note until official legal text or counsel confirms it."
        elif source_count >= 2 and independently_carried(support):
            status = "source_supported"
            safe_use = "May be used as a sourced coverage point with article names, dates, and URLs; still verify originals."
        elif source_count >= 2:
            # Several outlets, one moment. This was "source_supported"
            # with a green pill and "may be used as a sourced coverage
            # point" under it -- which is the mistake the whole
            # independence gap exists to stop, offered to a party
            # about to stand at a podium.
            status = "same_moment"
            safe_use = (
                f"{source_count} outlets carried this within "
                f"{INDEPENDENT_GAP_MINUTES} minutes of each other, so it is one "
                "story reaching several desks rather than several outlets "
                "confirming it. Attribute it; do not call it corroborated."
            )
        else:
            status = "single_source"
            safe_use = "Use cautiously as one-source reporting; do not make it the central factual claim without another source."

        rows.append({
            # The claim as matched, and the claim as shown. They differ
            # when the briefing attached a label to it.
            "claim": claim,
            "display_claim": display_claim(claim),
            "status": status,
            "supporting_article_count": len(support),
            "supporting_source_count": source_count,
            "supporting_article_ids": [article.id for article in support[:6]],
            "legal_review_required": legal_trigger,
            "safe_use": safe_use,
            "evidence": build_evidence_brief(support, limit=3),
        })
    return rows


def _candidate_claims(
    topic: str,
    requirements: Optional[str],
    extra_claims: list[str],
) -> list[str]:
    claims = [topic.strip()] if topic and topic.strip() else []
    if requirements:
        parts = re.split(r"[.;\n]+", requirements)
        claims.extend(part.strip(" -:") for part in parts if len(part.strip()) >= 8)
    claims.extend(item.strip() for item in extra_claims if item and item.strip())
    seen = set()
    unique = []
    for claim in claims:
        key = " ".join(claim.lower().split())
        if not key or key in seen:
            continue
        seen.add(key)
        unique.append(claim)
    return unique[:10]


def claim_has_legal_trigger(claim: str) -> bool:
    text_value = claim.lower()
    legal_terms = [
        "law", "legal", "constitution", "constitutional", "criminal", "crime",
        "corruption", "investigation", "court", "prosecutor", "illegal",
        "закон", "устав", "уставен", "кривич", "криминал", "корупц",
        "истрага", "суд", "обвинител", "незакон",
    ]
    return any(term in text_value for term in legal_terms)


def claim_matrix_verification_notes(matrix: list[dict]) -> list[str]:
    notes = []
    for row in matrix:
        status = row.get("status")
        claim = row.get("display_claim") or row.get("claim")
        if status == "unsupported_by_current_data":
            notes.append(f"Unsupported by current stored data: {claim}")
        elif status == "single_source":
            notes.append(f"Find a second independent source before relying on: {claim}")
        elif status == "same_moment":
            notes.append(
                f"Several outlets carried this within {INDEPENDENT_GAP_MINUTES} "
                f"minutes, which is one story, not confirmation: {claim}"
            )
        elif status == "legal_review_required":
            notes.append(f"Legal review required before using this claim externally: {claim}")
    return notes


def claim_matrix_do_not_say(matrix: list[dict]) -> list[str]:
    warnings = []
    for row in matrix:
        status = row.get("status")
        claim = row.get("display_claim") or row.get("claim")
        if status == "unsupported_by_current_data":
            warnings.append(f"Do not state as fact because the current database does not support it: {claim}")
        elif status == "legal_review_required":
            warnings.append(f"Do not claim Macedonian law supports this before legal verification: {claim}")
    return warnings


def assess_briefing_confidence(
    articles: list[Article],
    source_count: int,
    legal_context: list[dict],
    total_articles: Optional[int] = None,
) -> dict:
    """How much coverage stands behind this, and how much of it is shown.

    ``articles`` is the evidence set the caller is going to display,
    which is capped so a pack stays readable. ``total_articles`` is how
    many actually matched. They were the same number until a caller
    capped its list at eight: the pack then reported "8 matched
    articles in the response window" when there were ten, and -- worse,
    because volume feeds the score -- rated its own confidence medium
    instead of high on the strength of the cap. The count a reader sees
    is the real one; the cap only decides how many get listed.
    """
    if not articles:
        return {
            "level": "low",
            "score": 15,
            "reason": "No stored source coverage matched the query.",
        }
    matched = max(total_articles or 0, len(articles))

    official_or_lawyer_refs = [
        item for item in legal_context
        if item.get("status") in {"official", "lawyer_verified"}
    ]
    score = 30
    score += min(30, matched * 3)
    score += min(25, source_count * 5)
    if official_or_lawyer_refs:
        score += 15
    score = min(95, score)
    if score >= 75:
        level = "high"
    elif score >= 50:
        level = "medium"
    else:
        level = "low"
    return {
        "level": level,
        "score": score,
        "article_count": matched,
        # What the evidence list below actually holds, so a pack that
        # shows a sample can say so instead of letting its cap pass as
        # the finding.
        "evidence_shown": len(articles),
        "source_count": source_count,
        "official_legal_refs": len(official_or_lawyer_refs),
        "reason": (
            "Confidence is based on stored article volume, source diversity, and whether official/legal references exist. "
            "It is not a truth score."
        ),
    }


def build_grounding_contract(
    evidence_brief: list[dict],
    citation_pack: list[dict],
    claim_support_matrix: list[dict],
    legal_context: list[dict],
    confidence: dict,
) -> dict:
    """Summarize what can be safely used without inventing beyond sources."""
    source_count = confidence.get("source_count") or len({
        item.get("source_name")
        for item in evidence_brief
        if item.get("source_name")
    })
    article_count = confidence.get("article_count") or len(evidence_brief)
    unsupported = [
        item for item in claim_support_matrix
        if item.get("status") == "unsupported_by_current_data"
    ]
    # A burst counts here too. Both mean nobody has independently
    # stood this up, and only one of them was being counted.
    single_source = [
        item for item in claim_support_matrix
        if item.get("status") in ("single_source", "same_moment")
    ]
    legal_review_claims = [
        item for item in claim_support_matrix
        if item.get("legal_review_required") or item.get("status") == "legal_review_required"
    ]
    legal_review_refs = [
        item for item in legal_context
        if item.get("requires_lawyer_review")
    ]
    citation_ready = bool(citation_pack)
    evidence_ready = article_count >= 3 and source_count >= 2
    legal_review_required = bool(legal_review_claims or legal_review_refs)
    blocked_claims = [
        item.get("claim")
        for item in [*unsupported, *legal_review_claims]
        if item.get("claim")
    ]
    caution_claims = [
        item.get("claim")
        for item in single_source
        if item.get("claim")
    ]

    if unsupported or legal_review_required:
        decision = "hold"
        public_use = "Internal prep only until unsupported claims and legal-review items are cleared."
    elif not evidence_ready or not citation_ready or single_source:
        decision = "caution"
        public_use = "Use cautious wording, cite sources directly, and label single-source items clearly."
    else:
        decision = "ready"
        public_use = "Usable as a sourced briefing draft with citations attached."

    return {
        "decision": decision,
        "public_use": public_use,
        "evidence_ready": evidence_ready,
        "citation_ready": citation_ready,
        "legal_review_required": legal_review_required,
        "article_count": article_count,
        "source_count": source_count,
        "citation_count": len(citation_pack),
        "unsupported_claim_count": len(unsupported),
        "single_source_claim_count": len(single_source),
        "legal_review_count": len(legal_review_claims) + len(legal_review_refs),
        "blocked_public_claims": blocked_claims[:10],
        "caution_claims": caution_claims[:10],
        "rules": [
            "Use article titles, dates, source names, URLs, and citation labels exactly as stored.",
            "Do not turn reported allegations into proven facts.",
            "Do not make legal conclusions unless the legal reference is official or lawyer verified.",
            "Single-source items can be mentioned only as single-source reporting.",
            "Unsupported claims must stay out of public statements.",
        ],
    }


def build_claims_to_verify(
    topic: str,
    requirements: Optional[str],
    articles: list[Article],
    legal_context: list[dict],
) -> list[str]:
    checks = [
        "Verify exact dates, names, and numbers against the original article URLs before speaking publicly.",
        "Separate what a source reported from what the party independently knows or alleges.",
    ]
    if not articles:
        checks.append(f"No stored articles matched '{topic}'; ingest more sources or broaden the query before relying on this briefing.")
    if requirements:
        checks.append(f"Check the requested angle against documents or official records before claiming it: {requirements}")
    if len({article.source_id for article in articles}) <= 1 and articles:
        checks.append("Only one source is represented; find a second independent source before using this as a central claim.")
    if not any(item.get("status") in {"official", "lawyer_verified"} for item in legal_context):
        checks.append("Legal references are research leads unless marked official or lawyer verified; do not present them as legal advice.")
    checks.append("For accusations of corruption, criminal conduct, or illegality, cite official proceedings or phrase as a request for investigation.")
    return checks
