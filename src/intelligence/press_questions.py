"""The questions a party will be asked, derived from its own weak points.

The briefing already carried a Q&A section, and it was the same three
questions every time -- what is your strongest evidence, is this legally
confirmed, what still needs verification. Useful prompts, but they are
not what happens in the room. A journalist at a press conference does
not ask a party to describe its position; they look for the place the
position does not hold and ask about that.

The product can already see those places, because it computed them for
other reasons: the claim the stored articles do not support, the fact
resting on one outlet, the accusation that needs counsel before it is
said out loud, the opponent saying the opposite, the attack language
already running against the party itself. Each is a question waiting to
be asked, and the briefing was listing them as warnings on one screen
while promising the speaker a Q&A on another.

So the questions are generated from the briefing's own gaps, hardest
first, each carrying the weakness it came from and an answer that stays
inside what the evidence supports. The hardest question is the one most
likely to produce the headline, which is the one worth rehearsing.

These are the questions the evidence implies, not a prediction of what
any particular journalist will ask. The payload says so, because a
speaker who believes this is the whole list will be caught by the one
it could not see.
"""

from typing import Iterable, Optional

QUESTION_LIMIT = 10

RISK_ORDER = {"high": 0, "medium": 1, "low": 2}

# Claim statuses that mean the party cannot state the thing as fact.
UNSUPPORTED = "unsupported_by_current_data"
NEEDS_LAWYER = "legal_review_required"
ONE_OUTLET = "single_source"


def _shorten(text: Optional[str], words: int = 14) -> str:
    parts = (text or "").split()
    if len(parts) <= words:
        return " ".join(parts)
    return " ".join(parts[:words]) + "..."


def _citation_for(claim: dict) -> list[dict]:
    return [
        {
            "source_name": item.get("source_name"),
            "claim": item.get("claim"),
            "url": item.get("url"),
        }
        for item in (claim.get("evidence") or [])[:2]
    ]


def _is_label_derived(row: dict) -> bool:
    """Whether this matrix row came from a form field rather than a claim.

    The briefing turns "entities to mention" and "opponents to address"
    into claims so the matcher can look for them, which is reasonable for
    matching and wrong for questioning: asking "has anyone else confirmed
    Venko Filipce" is not a question. Opponents get their own question
    further down; names to mention get none.
    """
    display = row.get("display_claim")
    return bool(display) and display != row.get("claim")


def _unsupported_claims(matrix: Iterable[dict]) -> list[dict]:
    questions = []
    for row in matrix:
        if row.get("status") != UNSUPPORTED:
            continue
        if _is_label_derived(row):
            continue
        claim = _shorten(row.get("display_claim") or row.get("claim"))
        questions.append({
            "question": f"What is your evidence for \"{claim}\"?",
            "why_they_will_ask": (
                "Nothing in the stored coverage supports this claim, so it is the "
                "first thing that will be challenged."
            ),
            "how_to_answer": (
                "Do not assert it. Say the party is raising a concern and is seeking "
                "documents, or drop the claim from the statement."
            ),
            "risk": "high",
            "evidence": [],
        })
    return questions


def _legal_claims(matrix: Iterable[dict], legal_context: list[dict]) -> list[dict]:
    questions = []
    for row in matrix:
        if row.get("status") != NEEDS_LAWYER and not row.get("legal_review_required"):
            continue
        if _is_label_derived(row):
            continue
        claim = _shorten(row.get("display_claim") or row.get("claim"))
        area = (legal_context[0].get("area") if legal_context else None) or "the relevant law"
        questions.append({
            "question": f"Are you accusing someone of a crime when you say \"{claim}\"?",
            "why_they_will_ask": (
                f"This wording touches {area}, and a direct accusation from a podium "
                "is reportable in itself."
            ),
            "how_to_answer": (
                "Separate what is reported from what is proven. Say the party wants "
                "the institutions to establish the facts, and do not name a crime "
                "until counsel has cleared the wording."
            ),
            "risk": "high",
            "evidence": _citation_for(row),
        })
    return questions


def _single_source_claims(matrix: Iterable[dict], single_source: list[dict]) -> list[dict]:
    """One question per claim, not per outlet.

    Collapsing two claims that happen to share an outlet produced "Only
    Telma has reported that" with nothing to attach "that" to, which is
    not something anyone can rehearse an answer to.
    """
    questions = []
    covered: set[str] = set()
    for row in matrix:
        if row.get("status") != ONE_OUTLET:
            continue
        if _is_label_derived(row):
            continue
        evidence = _citation_for(row)
        outlet = (evidence[0].get("source_name") if evidence else None) or "one outlet"
        claim = _shorten(row.get("display_claim") or row.get("claim"))
        covered.add(claim)
        questions.append({
            "question": f"Only {outlet} has reported \"{claim}\". Has anyone else confirmed it?",
            "why_they_will_ask": (
                "The claim rests on a single outlet, so the honest answer is no, and "
                "it is better given than extracted."
            ),
            "how_to_answer": (
                f"Attribute it to {outlet} rather than stating it as established, and "
                "say the party is looking for independent confirmation."
            ),
            "risk": "medium",
            "evidence": evidence,
        })
    for item in single_source[:2]:
        claim = _shorten(item.get("claim"))
        if claim in covered:
            continue
        covered.add(claim)
        questions.append({
            "question": (
                f"Your briefing leans on {item.get('source_name')} for "
                f"\"{claim}\". Why is no one else reporting it?"
            ),
            "why_they_will_ask": "Single-source material is the easiest thing to push back on.",
            "how_to_answer": (
                "Say what the outlet reported, name it, and do not extend the claim "
                "beyond the article."
            ),
            "risk": "medium",
            "evidence": [{
                "source_name": item.get("source_name"),
                "claim": item.get("claim"),
                "url": item.get("url"),
            }],
        })
    return questions


def _opponent_questions(opponents: Iterable[dict]) -> list[dict]:
    questions = []
    for item in list(opponents)[:3]:
        name = item.get("name") or item.get("label")
        if not name:
            continue
        line = _shorten(item.get("claim") or item.get("title"), 16)
        questions.append({
            "question": f"{name} says the opposite. How do you respond?",
            "why_they_will_ask": (
                f"{name} is on the record in the same coverage" + (f": {line}" if line else ".")
            ),
            "how_to_answer": (
                "Answer the argument with the party's own sourced material. Do not "
                "characterise their motive; the motive is not in the evidence."
            ),
            "risk": "medium",
            "evidence": [{
                "source_name": item.get("source_name"),
                "claim": item.get("claim") or item.get("title"),
                "url": item.get("url"),
            }] if item.get("url") else [],
        })
    return questions


def _incoming_attack_questions(
    attack_categories: dict, attack_details: list[dict] | None = None
) -> list[dict]:
    """The party is also being written about, and will be asked about that.

    This is usually the hardest question in the list, and it used to
    arrive with an empty evidence list -- a count of five items and
    nothing to read. The detections behind the count are stored, so
    the articles come with it.
    """
    questions = []
    details = attack_details or []
    for category, count in sorted(attack_categories.items(), key=lambda row: -row[1])[:2]:
        theme = category.replace("_", " ")
        evidence = [
            {
                "source_name": detail.get("reported_by"),
                "claim": detail.get("allegation") or detail.get("title"),
                "url": detail.get("url"),
                "published_at": detail.get("published_at"),
            }
            for detail in details
            if category in (detail.get("categories") or [])
        ][:3]
        questions.append({
            "question": f"What about the {theme} coverage about your own party?",
            "why_they_will_ask": (
                f"{count} item(s) in this same window use {theme} language about the "
                "party, so raising the topic invites the comparison."
            ),
            "how_to_answer": (
                "Expect it and have one prepared sentence. Changing the subject on "
                "camera is the clip that gets used."
            ),
            "risk": "high" if count >= 3 else "medium",
            "evidence": evidence,
        })
    return questions


def _standing_questions(topic: str, decision: str) -> list[dict]:
    questions = [{
        "question": f"Why are you raising {topic} now?",
        "why_they_will_ask": "Timing is asked at every press conference and is rarely prepared for.",
        "how_to_answer": (
            "Give the reason from the coverage itself -- a date, a document, a "
            "development -- rather than a political one."
        ),
        "risk": "low",
        "evidence": [],
    }]
    if decision == "hold":
        questions.append({
            "question": "Can you stand behind every claim you just made?",
            "why_they_will_ask": (
                "The grounding check on this briefing came back hold, which means at "
                "least one element is not ready to be said in public."
            ),
            "how_to_answer": (
                "Do not hold the conference on this material yet. If it cannot be "
                "postponed, speak only to the items marked source-supported."
            ),
            "risk": "high",
            "evidence": [],
        })
    return questions


def _one_story_questions(one_story: list[dict]) -> list[dict]:
    """Several outlets, one story -- and the room knows it.

    A spokesperson who says "three outlets reported it" about a burst
    will be corrected from the floor, which is a worse moment than
    not having said it.
    """
    questions = []
    seen: set[str] = set()
    for row in one_story[:2]:
        claim = _shorten(row.get("claim") or row.get("title"))
        if not claim or claim in seen:
            continue
        seen.add(claim)
        questions.append({
            "question": (
                f"Isn't \"{claim}\" one story that several portals picked up, "
                "rather than several outlets confirming it?"
            ),
            "why_they_will_ask": (
                row.get("corroboration_note")
                or "The outlets carrying this published within the same short window."
            ),
            "how_to_answer": (
                "Concede the point and attribute it: say which outlet reported it "
                "first and that the others carried the same report. Do not count "
                "them as independent confirmation."
            ),
            "risk": "medium",
            # These rows are evidence items themselves, not matrix
            # rows carrying a nested evidence list, so _citation_for
            # finds nothing on them.
            "evidence": [{
                "source_name": row.get("source_name"),
                "claim": row.get("claim") or row.get("title"),
                "url": row.get("url"),
            }],
        })
    return questions


def build_press_questions(
    topic: str,
    claim_support_matrix: list[dict],
    single_source_claims: list[dict],
    legal_context: list[dict],
    attack_categories: dict,
    opponents: list[dict],
    grounding_contract: dict,
    one_story_claims: list[dict] | None = None,
    attack_details: list[dict] | None = None,
) -> dict:
    """Build the hostile half of a press conference from the briefing's gaps."""
    decision = grounding_contract.get("decision") or "caution"
    questions = [
        *_unsupported_claims(claim_support_matrix),
        *_legal_claims(claim_support_matrix, legal_context),
        *_single_source_claims(claim_support_matrix, single_source_claims),
        *_incoming_attack_questions(attack_categories or {}, attack_details or []),
        *_one_story_questions(one_story_claims or []),
        *_opponent_questions(opponents or []),
        *_standing_questions(topic, decision),
    ]

    # Same question from two gaps is one question to rehearse.
    seen: dict[str, dict] = {}
    for item in questions:
        seen.setdefault(item["question"], item)
    ordered = sorted(seen.values(), key=lambda item: RISK_ORDER[item["risk"]])
    ordered = ordered[:QUESTION_LIMIT]

    hardest = next((item for item in ordered if item["risk"] == "high"), None)
    if hardest:
        headline = f"The hardest question is likely: {hardest['question']}"
    elif ordered:
        headline = "No high-risk questions from the current evidence; rehearse the attribution answers."
    else:
        headline = "No briefing material to question yet."

    return {
        "topic": topic,
        "questions_prepared": len(ordered),
        "high_risk": sum(1 for item in ordered if item["risk"] == "high"),
        "headline": headline,
        "questions": ordered,
        "note": (
            "These are the questions this briefing's own evidence invites -- "
            "unsupported claims, single-source material, legal wording, and coverage "
            "about the party itself. They are not a prediction of what any particular "
            "journalist will ask, and the list cannot see anything outside the stored "
            "coverage."
        ),
    }
