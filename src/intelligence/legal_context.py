"""Which law applies to what a client is accused of.

The accusation decides this, never the client's name: no legal document
contains "Izet Mexhiti", so a name-driven lookup returned the same three
generic cards for every accusation. Detected attack categories lead the
search, each carrying the words a legal text would actually use.

Nothing here is legal advice, and the module is built so it cannot drift
into pretending otherwise. A stored document carries its own source
status; anything else is a starter card that says, on the card, that it
is a checklist and not a source.
"""

from typing import Iterable, Optional

from sqlalchemy import or_
from sqlalchemy.orm import Session

from src.models.database import LegalDocument, LegalSourceStatus
from src.search.terms import briefing_terms


# What a detected attack category means for legal research. ``terms`` are words
# a stored legal document would actually contain, listed English/Macedonian/
# Albanian in turn so a truncated search still covers all three languages.
# ``card`` is the checklist to fall back on when nothing relevant is stored.
_ALLEGATION_LEGAL_PROFILES: dict[str, dict] = {
    "corruption": {
        "terms": [
            "corruption", "\u043a\u043e\u0440\u0443\u043f\u0446\u0438\u0458\u0430", "korrupsion",
            "bribery", "\u043f\u043e\u0442\u043a\u0443\u043f", "ryshfet",
            "public procurement", "\u0458\u0430\u0432\u043d\u0438 \u043d\u0430\u0431\u0430\u0432\u043a\u0438", "prokurim publik",
            "abuse of office", "\u0437\u043b\u043e\u0443\u043f\u043e\u0442\u0440\u0435\u0431\u0430 \u043d\u0430 \u0441\u043b\u0443\u0436\u0431\u0435\u043d\u0430 \u043f\u043e\u043b\u043e\u0436\u0431\u0430",
        ],
        "card": {
            "area": "Corruption and abuse of office allegations",
            "use_for": "Claims about bribery, tenders, public procurement, or misuse of a public position.",
            "guidance": (
                "Answer with procurement records, published decisions, and dates. Do not confirm "
                "or deny on behalf of an institution that has not ruled, and do not call the "
                "allegation false without the document that shows it."
            ),
            "status": "starter_reference_needs_official_text",
        },
    },
    "crime_legal": {
        "terms": [
            "criminal code", "\u043a\u0440\u0438\u0432\u0438\u0447\u0435\u043d \u0437\u0430\u043a\u043e\u043d\u0438\u043a", "kod penal",
            "investigation", "\u0438\u0441\u0442\u0440\u0430\u0433\u0430", "hetim",
            "indictment", "\u043e\u0431\u0432\u0438\u043d\u0435\u043d\u0438\u0435", "aktakuz\u00eb",
            "criminal proceedings", "\u043a\u0440\u0438\u0432\u0438\u0447\u043d\u0430 \u043f\u043e\u0441\u0442\u0430\u043f\u043a\u0430",
        ],
        "card": {
            "area": "Criminal allegations and active proceedings",
            "use_for": "Reported investigations, arrests, charges, or trials.",
            "guidance": (
                "State which stage the case has actually reached -- allegation, investigation, "
                "charge, or final judgment -- and attribute each to the body that announced it. "
                "Commenting on an active case can itself be restricted."
            ),
            "status": "starter_reference_needs_official_text",
        },
    },
    "ethics_nepotism": {
        "terms": [
            "conflict of interest", "\u0441\u0443\u0434\u0438\u0440 \u043d\u0430 \u0438\u043d\u0442\u0435\u0440\u0435\u0441\u0438", "konflikt interesi",
            "nepotism", "\u043d\u0435\u043f\u043e\u0442\u0438\u0437\u0430\u043c", "nepotiz\u00ebm",
            "asset declaration", "\u0430\u043d\u043a\u0435\u0442\u0435\u043d \u043b\u0438\u0441\u0442", "deklarim i pasuris\u00eb",
            "public officials", "\u0458\u0430\u0432\u043d\u0438 \u0444\u0443\u043d\u043a\u0446\u0438\u043e\u043d\u0435\u0440\u0438",
        ],
        "card": {
            "area": "Conflict of interest and public-official duties",
            "use_for": "Claims about appointments, hiring relatives, declared assets, or private benefit from office.",
            "guidance": (
                "Point to the declaration, appointment decision, or register entry. Where no "
                "record exists, say what was requested and from whom, rather than asserting "
                "compliance that nothing on file can show."
            ),
            "status": "starter_reference_needs_official_text",
        },
    },
    "competence": {
        "terms": [
            "accountability", "\u043e\u0434\u0433\u043e\u0432\u043e\u0440\u043d\u043e\u0441\u0442", "p\u00ebrgjegj\u00ebsi",
            "parliamentary oversight", "\u043f\u0430\u0440\u043b\u0430\u043c\u0435\u043d\u0442\u0430\u0440\u0435\u043d \u043d\u0430\u0434\u0437\u043e\u0440", "mbik\u00ebqyrje parlamentare",
            "resignation", "\u043e\u0441\u0442\u0430\u0432\u043a\u0430", "dor\u00ebheqje",
        ],
        "card": {
            "area": "Political criticism of performance",
            "use_for": "Claims of failure or incompetence, and calls to resign.",
            "guidance": (
                "This is usually protected political debate rather than a legal matter. Answer "
                "with outcomes, figures, and dates, and avoid turning a political dispute into a "
                "legal threat."
            ),
            "status": "starter_reference_needs_official_text",
        },
    },
    "personal_attack": {
        "terms": [
            "defamation", "\u043a\u043b\u0435\u0432\u0435\u0442\u0430", "shpifje",
            "insult", "\u043d\u0430\u0432\u0440\u0435\u0434\u0430", "fyerje",
            "honour and reputation", "\u0447\u0435\u0441\u0442 \u0438 \u0443\u0433\u043b\u0435\u0434", "nder dhe reputacion",
            "personal data", "\u043b\u0438\u0447\u043d\u0438 \u043f\u043e\u0434\u0430\u0442\u043e\u0446\u0438",
        ],
        "card": {
            "area": "Defamation, insult, and personal reputation",
            "use_for": "Personal attacks, name-calling, or claims about private life.",
            "guidance": (
                "Separate a value judgment from a factual assertion -- only the second can be "
                "proven false. Preserve the original post and its timestamp before replying, and "
                "weigh whether replying amplifies it."
            ),
            "status": "starter_reference_needs_official_text",
        },
    },
}


def _allegation_legal_terms(allegation_categories: Iterable[str]) -> list[str]:
    """Legal search terms for the categories the coverage was attacked under."""
    terms = []
    for category in dict.fromkeys(allegation_categories):
        profile = _ALLEGATION_LEGAL_PROFILES.get(category)
        if profile:
            terms.extend(profile["terms"][:6])
    return terms


def allegation_research_notes(risk_item: dict, notes: Optional[str]) -> Optional[str]:
    """Join the client's own notes with the sentences they were attacked in.

    The stored-document search runs on words a legal text would contain, and
    for a response pack those words are in the allegation, not in the notes.
    """
    parts = [notes] if notes else []
    parts.extend(
        detail["allegation"]
        for detail in (risk_item.get("attack_details") or [])[:5]
        if detail.get("allegation")
    )
    return " ".join(parts) or None


def macedonian_legal_context(
    db: Session,
    country_code: str,
    topic: str,
    requirements: Optional[str],
    allegation_categories: Iterable[str] = (),
) -> list[dict]:
    """Return stored legal references first, then starter fallback cards.

    ``allegation_categories`` are the attack categories detected on the matched
    coverage, and they lead the search. What a client is accused of decides
    which law applies; their name never appears in a legal document, so a
    name-driven lookup returns the same generic cards for every accusation.
    """
    text_value = f"{topic} {requirements or ''}".lower()
    profiles = [
        _ALLEGATION_LEGAL_PROFILES[category]
        for category in dict.fromkeys(allegation_categories)
        if category in _ALLEGATION_LEGAL_PROFILES
    ]
    terms = list(dict.fromkeys([
        *_allegation_legal_terms(allegation_categories),
        *briefing_terms(topic, requirements),
    ]))
    conditions = []
    for term in terms[:12]:
        pattern = f"%{term}%"
        conditions.append(or_(
            LegalDocument.title.ilike(pattern),
            LegalDocument.legal_area.ilike(pattern),
            LegalDocument.summary.ilike(pattern),
            LegalDocument.reference_text.ilike(pattern),
            LegalDocument.article_refs.ilike(pattern),
        ))
    if conditions:
        documents = (
            db.query(LegalDocument)
            .filter(LegalDocument.country_code == country_code)
            .filter(or_(*conditions))
            .order_by(LegalDocument.confidence_score.desc(), LegalDocument.updated_at.desc())
            .limit(5)
            .all()
        )
        if documents:
            return [_legal_context_from_document(document) for document in documents]

    # The accusation-specific card first: it is the one an operator acts on.
    cards = [
        *(profile["card"] for profile in profiles),
        {
            "area": "Freedom of expression and public debate",
            "use_for": "Political speech, criticism, press statements, media response.",
            "guidance": (
                "Frame statements as opinion, public-interest criticism, or sourced factual claims. "
                "Avoid presenting unverified allegations as final legal conclusions."
            ),
            "status": "starter_reference_needs_official_text",
        },
        {
            "area": "Defamation and insult risk",
            "use_for": "Responding to attacks or making allegations about opponents.",
            "guidance": (
                "Use evidence, dates, and sources. Prefer 'we ask institutions to investigate' "
                "over direct accusations unless official records support the claim."
            ),
            "status": "starter_reference_needs_official_text",
        },
        {
            "area": "Presumption of innocence",
            "use_for": "Criminal allegations, corruption claims, investigations.",
            "guidance": (
                "If discussing investigations or accusations, distinguish allegation, investigation, "
                "charge, and final judgment."
            ),
            "status": "starter_reference_needs_official_text",
        },
    ]
    if any(term in text_value for term in ("election", "campaign", "избор", "кампањ")):
        cards.append({
            "area": "Election and campaign communications",
            "use_for": "Campaign-period press conferences and party messaging.",
            "guidance": (
                "Check election silence, paid political advertising, financing, and equal-access rules "
                "before publishing campaign claims."
            ),
            "status": "starter_reference_needs_official_text",
        })
    return [_starter_legal_context_card(card) for card in cards]


def _legal_context_from_document(document: LegalDocument) -> dict:
    verified = document.source_status in {
        LegalSourceStatus.OFFICIAL,
        LegalSourceStatus.LAWYER_VERIFIED,
    }
    lawyer_verified = document.source_status == LegalSourceStatus.LAWYER_VERIFIED
    return {
        "area": document.legal_area,
        "use_for": document.title,
        "guidance": document.summary or document.reference_text or "Stored legal reference. Review source before relying on it.",
        "status": document.source_status.value,
        "source_url": document.source_url,
        "article_refs": document.article_refs,
        "confidence_score": document.confidence_score,
        "legal_basis_status": (
            "lawyer_verified" if lawyer_verified
            else "official_research_reference" if verified
            else "research_lead_needs_review"
        ),
        "requires_lawyer_review": not lawyer_verified,
        "safe_use": (
            "Can be cited as a lawyer-verified legal reference, while still checking the exact context."
            if lawyer_verified else
            "Use as an official research reference only; verify exact articles and current amendments before public legal claims."
            if verified else
            "Use only as a research lead. Do not say the law supports the position until the exact text is verified."
        ),
        "warning": "This is communications support, not legal advice. Final legal positions require qualified Macedonian counsel.",
    }


def _starter_legal_context_card(card: dict) -> dict:
    return {
        **card,
        "source_url": None,
        "article_refs": None,
        "confidence_score": 0.2,
        "legal_basis_status": "starter_reference_needs_official_text",
        "requires_lawyer_review": True,
        "safe_use": "Use only as a checklist prompt. Add an official or lawyer-reviewed legal reference before relying on it.",
        "warning": "Starter cards are not legal sources. They only tell operators what to verify.",
    }
