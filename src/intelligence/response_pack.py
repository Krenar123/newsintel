"""The response pack: what a client is accused of, and what to say back.

One screen's worth of work, assembled from parts that each answer one
question. What is being alleged and by whom (attack analysis). Which law
applies to that allegation (legal context). Whether it has happened
before (precedent). What can safely be asserted (the grounding layer
underneath). And the drafts themselves, in the client's own language.

Nothing here invents a fact. Every claim that reaches a client traces to
a stored article or a stored legal reference, the AI drafts are optional
and fail closed, and the parts that cannot be established say so rather
than filling the gap -- an empty precedent search reports that the
archive is too shallow, not that nothing happened.
"""

import datetime
from typing import Iterable, Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from src.clock import utc_now
from src.intelligence.drafting import response_draft_version
from src.intelligence.grounded_ai import grounded_work_product_generation
from src.intelligence.grounding import (
    assess_briefing_confidence,
    build_citation_pack,
    build_claim_support_matrix,
    build_claims_to_verify,
    build_evidence_brief,
    build_grounding_contract,
    claim_matrix_verification_notes,
)
from src.intelligence.legal_articles import (
    allegation_label,
    article_citation,
    find_articles,
    legal_reading,
)
from src.intelligence.situation import build_situation_summary
from src.intelligence.legal_context import (
    allegation_research_notes,
    macedonian_legal_context,
)
from src.models.database import Article, Client, ClientWatchlistItem
from src.processing.attack_analysis import CATEGORY_TERMS, detect_attack_categories
from src.search.client_articles import articles_for_watchlist_item


def build_response_pack(
    db: Session,
    client: Client,
    item: ClientWatchlistItem,
    risk_item: dict,
    source_articles: list[Article],
    since: datetime.datetime,
    matched_total: int | None = None,
) -> dict:
    """``source_articles`` is the evidence set to show; ``matched_total``
    is how many matched. The caller caps the first and must pass the
    second, or the cap gets reported as the amount of coverage."""
    severity = risk_item.get("severity", "none")
    article_count = risk_item.get("article_count", 0)
    source_count = risk_item.get("source_count", 0)
    attack_count = risk_item.get("attack_count", 0)
    negative_count = risk_item.get("negative_count", 0)
    target = item.label

    # Composed from the detections rather than counted over them: who
    # said it, what they said, which outlet and when are all stored,
    # and none of them used to appear.
    situation = build_situation_summary(
        target, risk_item, max(1, (utc_now() - since).days),
    )
    # No "Latest examples" tail any more: it appended the three newest
    # titles with no outlet and no date, and in a burst -- three
    # portals running one story within twenty minutes -- that printed
    # the same headline three times under a heading promising
    # examples. The summary above already names the outlet, the date
    # and the sentence, and the evidence list below carries the rest
    # with citation labels.
    summary = situation["text"]

    posture = _response_posture(severity, attack_count, client.risk_tolerance)
    legal_flags = _legal_review_flags(source_articles, attack_count, severity)
    evidence_brief = build_evidence_brief(source_articles)
    citation_pack = build_citation_pack(evidence_brief)
    legal_context = macedonian_legal_context(
        db,
        client.country_code,
        item.label,
        allegation_research_notes(risk_item, item.notes),
        allegation_categories=risk_item.get("attack_categories") or {},
    )
    # The third part of the answer, beside what happened and what
    # happened before: the provisions whose own wording matches the
    # allegation, quoted rather than summarised, and only the ones in
    # force when the coverage ran.
    legal_articles = legal_reading(
        [
            article_citation(article, at=since)
            for article in find_articles(
                db,
                _article_search_terms(risk_item.get("attack_categories") or {}),
                at=since,
            )
        ],
        allegation_label(risk_item.get("attack_categories") or {}),
    )
    claim_support_matrix = build_claim_support_matrix(
        topic=item.label,
        requirements=item.notes,
        articles=source_articles,
        legal_context=legal_context,
        extra_claims=[],
    )
    confidence = assess_briefing_confidence(
        source_articles, source_count, legal_context,
        total_articles=matched_total if matched_total is not None else article_count,
    )
    grounding_contract = build_grounding_contract(
        evidence_brief=evidence_brief,
        citation_pack=citation_pack,
        claim_support_matrix=claim_support_matrix,
        legal_context=legal_context,
        confidence=confidence,
    )
    attack_analysis = _response_attack_analysis(
        target=target,
        risk_item=risk_item,
        source_articles=source_articles,
        posture=posture,
    )
    precedent = _allegation_precedent(
        db,
        item,
        {article.id for article in source_articles},
        risk_item.get("attack_categories") or {},
        since,
    )
    attack_analysis["historical_context_note"] = precedent["headline"]
    claims_to_verify = build_claims_to_verify(item.label, item.notes, source_articles, legal_context)
    claims_to_verify.extend(claim_matrix_verification_notes(claim_support_matrix))
    if any(item.get("requires_lawyer_review") for item in legal_context):
        legal_flags.append("Legal context includes research leads or official references that still require qualified lawyer review before public legal claims.")
    response_strategy = _response_strategy(
        target=target,
        severity=severity,
        posture=posture,
        risk_item=risk_item,
        evidence_brief=evidence_brief,
        citation_pack=citation_pack,
        claim_support_matrix=claim_support_matrix,
        claims_to_verify=claims_to_verify,
        legal_flags=legal_flags,
        legal_context=legal_context,
        grounding_contract=grounding_contract,
    )
    evidence_steps = [
        "Save URLs, timestamps, source names, and full post/article text.",
        "Preserve screenshots before responding, especially for social posts.",
        "Separate factual claims from opinion or political criticism.",
        "Collect documents or public records that support any factual correction.",
    ]

    draft_responses = [
        response_draft_version(
            version_id="holding_statement",
            tone="cautious holding statement",
            use_case="Use when the story is still developing or evidence needs verification.",
            status="internal_review",
            public_readiness="caution",
            target=target,
            text=(
                f"We have seen the recent claims concerning {target}. "
                f"{response_strategy['safe_opening']} "
                "We ask media and public figures to rely on verified information and to correct any unsupported statements."
            ),
        ),
        response_draft_version(
            version_id="firm_rebuttal",
            tone="firm rebuttal",
            use_case="Use only when evidence/citations support a stronger public reply.",
            status="internal_review",
            public_readiness="caution",
            target=target,
            text=(
                f"{response_strategy['primary_line']} "
                "Any stronger claim should be made only after the evidence and legal-review items below are cleared."
            ),
        ),
        response_draft_version(
            version_id="request_correction",
            tone="request correction",
            use_case="Use when a source should clarify or correct a factual statement.",
            status="internal_review",
            public_readiness="caution",
            target=target,
            text=(
                f"We request that the source correct or clarify the statements made about {target}. "
                "If factual allegations are being made, they should be backed by evidence, dates, documents, and responsible attribution."
            ),
        ),
        response_draft_version(
            version_id="press_qa_answer",
            tone="press Q&A answer",
            use_case="Use as a short answer when journalists ask about the attack.",
            status="internal_review",
            public_readiness="caution",
            target=target,
            text=(
                f"Our answer on {target} is simple: we will separate sourced facts from claims and speculation. "
                f"{response_strategy['publication_gate']} "
                "Where claims are unsupported, they should not be repeated as fact."
            ),
        ),
    ]
    if severity in ("critical", "high"):
        draft_responses.append(
            response_draft_version(
                version_id="legal_review_hold",
                tone="legal-review hold",
                use_case="Use for high-risk allegations until counsel reviews wording.",
                status="legal_review",
                public_readiness="hold",
                target=target,
                text=(
                    "Because the claims may affect reputation and legal rights, we are preserving the record and will respond after legal review. "
                    "Until then, we ask all parties to avoid repeating unverified allegations."
                ),
            )
        )

    response_generation = grounded_work_product_generation(
        task=f"Explain the reported attack or criticism concerning {target} and draft a cautious response.",
        instructions=(
            f"Severity signal: {severity}. Recommended posture: {posture}. "
            "State who reported or alleged what only when the evidence identifies them. "
            "The answer should be a client-readable attack explanation, not a legal conclusion."
        ),
        citation_pack=citation_pack,
        legal_context=legal_context,
        language=client.language,
    )
    if response_generation.accepted:
        generated = response_generation.payload
        summary = generated["summary"]
        attack_analysis["ai_explanation"] = generated["answer"]
        response_strategy["ai_recommended_actions"] = generated["suggested_actions"]
        draft_responses.insert(0, response_draft_version(
            version_id="ai_evidence_bound_response",
            tone="evidence-bound",
            use_case="AI-assisted draft; use only after the cited originals are reviewed.",
            status="internal_review",
            public_readiness="caution",
            target=target,
            text=generated["answer"],
            language=client.language,
        ))

    return {
        "severity": severity,
        "situation_summary": summary,
        "evidence_brief": evidence_brief,
        "citation_pack": citation_pack,
        "claim_support_matrix": claim_support_matrix,
        "claims_to_verify": claims_to_verify,
        "confidence": confidence,
        "generation": response_generation.metadata(),
        "grounding_contract": grounding_contract,
        "attack_analysis": attack_analysis,
        "precedent": precedent,
        "situation": situation,
        "response_strategy": response_strategy,
        "recommended_posture": posture,
        "legal_review_flags": legal_flags,
        "legal_context": legal_context,
        "legal_articles": legal_articles,
        "evidence_steps": evidence_steps,
        "draft_responses": draft_responses,
    }


def _response_strategy(
    target: str,
    severity: str,
    posture: str,
    risk_item: dict,
    evidence_brief: list[dict],
    citation_pack: list[dict],
    claim_support_matrix: list[dict],
    claims_to_verify: list[str],
    legal_flags: list[str],
    legal_context: list[dict],
    grounding_contract: dict,
) -> dict:
    """Build a practical response plan from evidence and guardrails only."""
    source_count = risk_item.get("source_count", 0)
    article_count = risk_item.get("article_count", 0)
    attack_categories = risk_item.get("attack_categories") or {}
    top_attack = None
    if attack_categories:
        top_attack = sorted(attack_categories.items(), key=lambda row: row[1], reverse=True)[0][0].replace("_", " ")

    strongest_citations = []
    for citation in citation_pack[:4]:
        strongest_citations.append({
            "label": citation.get("label"),
            "source_name": citation.get("source_name"),
            "claim": citation.get("claim") or citation.get("inline"),
            "url": citation.get("url"),
            "safe_use": citation.get("safe_use"),
        })

    supported_claims = [
        item.get("claim")
        for item in claim_support_matrix
        if item.get("status") == "source_supported" and item.get("claim")
    ][:4]
    caution_claims = [
        item.get("claim")
        for item in claim_support_matrix
        if item.get("status") != "source_supported" and item.get("claim")
    ][:4]

    legal_review_required = bool(
        legal_flags
        or grounding_contract.get("legal_review_required")
        or any(item.get("requires_lawyer_review") for item in legal_context)
    )
    evidence_ready = bool(evidence_brief and citation_pack and source_count >= 2)
    decision = grounding_contract.get("decision") or "caution"

    if decision == "hold" or legal_review_required:
        publication_gate = "Do not publish a final factual or legal rebuttal until review clears the flagged items."
        public_posture = "Internal prep only"
    elif evidence_ready:
        publication_gate = "A cautious public response is usable if citation labels and source links stay attached."
        public_posture = "Cited cautious response"
    else:
        publication_gate = "Use only a short holding line until more source evidence is available."
        public_posture = "Holding line only"

    if strongest_citations:
        first = strongest_citations[0]
        primary_line = (
            f"The safest line is to acknowledge the coverage on {target}, point to the cited source trail "
            f"starting with [{first.get('label')}] {first.get('source_name')}, and avoid claims beyond what the sources say."
        )
    else:
        primary_line = (
            f"The safest line is to acknowledge the issue around {target}, say the team is checking the facts, "
            "and avoid a detailed rebuttal until stored evidence is available."
        )

    safe_opening = (
        f"The current database shows {article_count} matched items across {source_count} sources"
        + (f", with the main detected attack theme: {top_attack}." if top_attack else ".")
    )

    response_angle = (
        f"Respond to the {top_attack} theme with documented facts and calm wording."
        if top_attack else
        "Respond to the coverage pattern, not to assumed motives or unsupported claims."
    )

    return {
        "public_posture": public_posture,
        "decision": decision,
        "severity": severity,
        "primary_line": primary_line,
        "safe_opening": safe_opening,
        "response_angle": response_angle,
        "publication_gate": publication_gate,
        "evidence_to_use": strongest_citations,
        "supported_claims": supported_claims,
        "claims_to_avoid": [
            *caution_claims,
            *claims_to_verify[:4],
            "Do not state that a legal position is confirmed unless counsel has reviewed the exact law and facts.",
            "Do not accuse a person or institution of criminal conduct without official documents or proceedings.",
        ][:8],
        "questions_to_answer_before_publish": [
            "Which exact source sentence or document supports the response?",
            "Is the item multi-source, single-source, or only a low-spread mention?",
            "Are there legal terms, accusations, corruption claims, or criminal claims that need counsel review?",
            "Can the response be written as a correction request instead of a counter-accusation?",
        ],
        "operator_notes": [
            posture,
            "Keep citation labels attached when copying text outside the system.",
            "Use this as communications intelligence, not legal advice.",
        ],
    }


def _response_attack_analysis(
    target: str,
    risk_item: dict,
    source_articles: list[Article],
    posture: str,
) -> dict:
    """Explain the attack pattern without inventing actors or unsupported motives."""
    categories = risk_item.get("attack_categories") or {}
    sorted_categories = sorted(categories.items(), key=lambda row: row[1], reverse=True)
    top_category = sorted_categories[0][0].replace("_", " ") if sorted_categories else None
    source_counts: dict[str, int] = {}
    for article in source_articles:
        source_name = article.source.name if article.source else "Unknown"
        source_counts[source_name] = source_counts.get(source_name, 0) + 1
    top_sources = [
        source for source, _count in sorted(
            source_counts.items(),
            key=lambda row: (-row[1], row[0]),
        )[:5]
    ]
    article_count = risk_item.get("article_count", len(source_articles))
    source_count = risk_item.get("source_count", len(source_counts))
    attack_count = risk_item.get("attack_count", 0)
    attack_details = risk_item.get("attack_details") or []
    primary_detail = attack_details[0] if attack_details else {}

    if top_category:
        what = f"The strongest detected theme around {target} is {top_category}."
    elif attack_count:
        what = f"Attack-language is appearing around {target}, but the exact theme needs article review."
    elif source_count > 1:
        what = f"{target} is being discussed across multiple portals without a strong attack theme."
    else:
        what = f"{target} has limited recent coverage in the current response window."

    if source_count >= 5:
        spread = f"The story has broad portal spread across {source_count} sources."
    elif source_count >= 2:
        spread = f"The story appears in {source_count} sources, so treat it as a spreading issue."
    else:
        spread = "This is still a single-source or low-spread item; avoid amplifying it unless the claim is serious."

    return {
        "what_is_the_attack": what,
        "why_it_matters": (
            f"The system found {article_count} matched articles and {attack_count} attack-language signals. "
            "Use this as a triage signal, then read the source trail before speaking publicly."
        ),
        "where_it_spread": spread,
        "source_depth": f"{article_count} articles across {source_count} sources.",
        "safest_response_angle": posture,
        # Filled in from the precedent search, which is the only thing that
        # can say whether this has happened before.
        "historical_context_note": "",
        "top_sources": top_sources,
        "attack_categories": categories,
        "attacker": primary_detail.get("attacker"),
        "target": primary_detail.get("target") or target,
        "exact_allegation": primary_detail.get("allegation"),
        "quoted_speech": primary_detail.get("quote"),
        "relation_confidence": primary_detail.get("confidence"),
        "relation_confidence_label": primary_detail.get("confidence_label"),
        "extraction_basis": primary_detail.get("extraction_basis", []),
        "attack_details": attack_details[:8],
    }


def _response_posture(severity: str, attack_count: int, risk_tolerance: str) -> str:
    if severity in ("critical", "high"):
        return "Respond only with verified facts; preserve evidence and request legal review before naming accusers."
    if severity == "medium":
        return "Prepare a calm clarification and publish only if the story spreads beyond the first sources."
    if attack_count:
        return "Monitor closely; avoid amplifying the attack unless a correction is necessary."
    if risk_tolerance == "aggressive":
        return "A short factual rebuttal is acceptable, but avoid personal counterattacks."
    return "No public response is required yet; continue monitoring."


def _legal_review_flags(
    source_articles: list[Article],
    attack_count: int,
    severity: str,
) -> list[str]:
    flags = []
    combined = " ".join(
        f"{article.title} {article.content or ''}" for article in source_articles
    ).lower()
    serious_terms = [
        "corruption", "criminal", "crime", "fraud", "bribe", "investigation",
        "корупција", "криминал", "измама", "поткуп", "истрага",
    ]
    if any(term in combined for term in serious_terms):
        flags.append("Potential serious factual allegation; verify evidence before responding.")
    if attack_count > 0:
        flags.append("Attack-language detected; avoid defamatory counterclaims in response.")
    if severity in ("critical", "high"):
        flags.append("High reputational risk; lawyer review recommended before escalation.")
    if not flags:
        flags.append("No immediate legal escalation detected; keep response factual and proportionate.")
    return flags


PRECEDENT_LOOKBACK_DAYS = 540
PRECEDENT_SAMPLE_LIMIT = 400
PRECEDENT_EXAMPLES = 3


def _archive_start(db: Session) -> Optional[datetime.datetime]:
    """The oldest article held, which bounds any claim that something is new."""
    return db.query(func.min(func.coalesce(
        Article.published_at, Article.fetched_at, Article.ingested_at
    ))).scalar()


def _article_search_terms(attack_categories: dict) -> list[str]:
    """The allegation's own vocabulary, in all three languages.

    Interleaved across categories rather than concatenated. Retrieval
    caps how many terms it will put in one query, and a concatenated
    list means the first category spends the whole budget: a story
    alleging both a personal attack and corruption searched only for
    "liar" and "traitor" and found nothing, which is precisely the
    story where the legal text matters.

    The target's name is deliberately not included: a politician's name
    never appears in a statute, so adding it only dilutes the match.
    """
    by_category = [
        list(CATEGORY_TERMS.get(category, []))
        for category in attack_categories
    ]
    interleaved: list[str] = []
    for position in range(max((len(terms) for terms in by_category), default=0)):
        for terms in by_category:
            if position < len(terms):
                interleaved.append(terms[position])
    return list(dict.fromkeys(interleaved))


def _allegation_precedent(
    db: Session,
    item: ClientWatchlistItem,
    current_article_ids: set[int],
    current_categories: Iterable[str],
    since: datetime.datetime,
) -> dict:
    """Earlier coverage of this target under the same accusation.

    "Has this happened before" changes the response rather than decorating
    it: a repeat has to stay consistent with what was said last time, because
    a changed line becomes the story, and a first occurrence has nothing to
    be consistent with.

    The match is deliberately looser than the current window's attack
    detection -- same target and the same category language, rather than a
    named attacker in the same sentence. That detector is tuned for precision
    on today's story and would report almost no history. The payload says
    which signal it used and carries links for every episode, so an operator
    can check in one click rather than trust the count.
    """
    categories = [
        category for category in dict.fromkeys(current_categories)
        if category in CATEGORY_TERMS
    ]
    window_start = since - datetime.timedelta(days=PRECEDENT_LOOKBACK_DAYS)
    archive_start = _archive_start(db)
    base = {
        "lookback_days": PRECEDENT_LOOKBACK_DAYS,
        "window_start": window_start.date().isoformat(),
        "archive_starts": archive_start.date().isoformat() if archive_start else None,
        "signal": "same_target_same_category_language",
        "basis": (
            "Articles about this target, before the current window, carrying the "
            "same accusation category. Weaker than the attack detection on current "
            "coverage, so read the linked examples before relying on a count."
        ),
        "episodes": [],
    }
    if not categories:
        return {
            **base,
            "status": "no_allegation",
            "headline": (
                "No accusation category was detected in the current coverage, so "
                "there is nothing to match against earlier reporting."
            ),
            "guidance": "Re-check once the coverage names a specific allegation.",
        }

    rows = articles_for_watchlist_item(
        db, item, window_start, limit=PRECEDENT_SAMPLE_LIMIT
    )
    wanted = set(categories)
    buckets: dict[str, list[tuple[Article, Optional[datetime.datetime]]]] = {
        category: [] for category in categories
    }
    for article, _, _ in rows:
        if article.id in current_article_ids:
            continue
        article_date = article.published_at or article.fetched_at or article.ingested_at
        if article_date and article_date >= since:
            continue
        matched = wanted.intersection(
            detect_attack_categories(f"{article.title or ''} {article.content or ''}")
        )
        for category in matched:
            buckets[category].append((article, article_date))

    now = utc_now()
    episodes = []
    for category in categories:
        entries = buckets[category]
        if not entries:
            continue
        dates = sorted(date for _, date in entries if date)
        last_seen = dates[-1] if dates else None
        episodes.append({
            "category": category,
            "label": category.replace("_", " "),
            "article_count": len(entries),
            "source_count": len({
                article.source.name for article, _ in entries if article.source
            }),
            "first_seen": dates[0].date().isoformat() if dates else None,
            "last_seen": last_seen.date().isoformat() if last_seen else None,
            "days_since": (now - last_seen).days if last_seen else None,
            "examples": [
                {
                    "article_id": article.id,
                    "title": article.title,
                    "url": article.url,
                    "source_name": article.source.name if article.source else "Unknown",
                    "published_at": date.isoformat() if date else None,
                }
                for article, date in sorted(
                    entries, key=lambda row: row[1] or datetime.datetime.min, reverse=True
                )[:PRECEDENT_EXAMPLES]
            ],
        })
    episodes.sort(key=lambda episode: episode["article_count"], reverse=True)

    labels = ", ".join(category.replace("_", " ") for category in categories)
    if episodes:
        top = episodes[0]
        ago = (
            f"last seen {top['days_since']} days ago"
            if top["days_since"] is not None else "with no usable dates"
        )
        return {
            **base,
            "episodes": episodes,
            "status": "repeat",
            "headline": (
                f"{item.label} has faced {top['label']} coverage before: "
                f"{top['article_count']} articles across {top['source_count']} sources, {ago}."
            ),
            "guidance": (
                "Read what was said last time before drafting. Consistency with the "
                "earlier position matters more than the wording of this one, because "
                "a changed line becomes the story."
            ),
        }

    if archive_start is None or archive_start > window_start:
        held = (
            f"The archive starts {archive_start.date().isoformat()}, "
            if archive_start else "The archive is empty, "
        )
        return {
            **base,
            "status": "not_enough_history",
            "headline": (
                f"{held}inside the {PRECEDENT_LOOKBACK_DAYS}-day window, so earlier "
                f"{labels} coverage cannot be ruled out."
            ),
            "guidance": "Treat this as unknown rather than as new.",
        }

    return {
        **base,
        "status": "first_occurrence",
        "headline": (
            f"No earlier {labels} coverage of {item.label} in the "
            f"{PRECEDENT_LOOKBACK_DAYS} days before this window."
        ),
        "guidance": (
            "Nothing to stay consistent with, so this statement sets the record "
            "the next one will be measured against."
        ),
    }
