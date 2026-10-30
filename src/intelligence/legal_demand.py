"""Which legal gap to send counsel first, measured by what is being said.

The library already reports coverage against a fixed checklist: these
areas are required, these are present, these are missing. That answers
what is absent but not what is costing anything, and it treats every
absence as equally urgent. Election-conduct law and anti-corruption law
score the same when the corpus holds two election stories and eighty
corruption allegations.

Counsel time is the scarcest thing in this product -- it is one of the
external gates that cannot be worked around, and a qualified Macedonian
lawyer reviewing references is the only way a legal area ever becomes
citable. Spending the first hour of it on the area nobody is being
accused under is a real loss.

So this joins supply to demand. Supply is the library: what exists for
an area and whether counsel has actually signed it off. Demand is the
product's own attack detections: how often clients were accused under
that language in the window. The ranking is demand against the weakness
of the supply, so the top row is the area the product keeps needing and
still cannot cite.

Nothing here reads, writes or evaluates law. It reports where the
library is thin relative to use, and the scope line it produces is a
request to a lawyer, not an answer from one.
"""

from typing import Iterable, Optional

PRIORITY_LIMIT = 12

# Allegation categories the detector emits, mapped to the coverage keys
# the library already tracks. Categories absent here have no legal
# dimension worth sending to counsel on their own.
CATEGORY_TO_COVERAGE = {
    "corruption": "anti_corruption",
    "crime_legal": "criminal_procedure",
    "ethics_nepotism": "anti_corruption",
    "personal_attack": "defamation_media",
}

STATE_ORDER = {"unbacked": 0, "unverified": 1, "assigned": 2, "covered": 3}


# The library's own words for the supply side, so this cannot disagree
# with what the legal panel shows: covered means counsel signed something
# off, research_lead means a reference exists but has not been.
COVERAGE_STATE = {
    "covered": "covered",
    "research_lead": "unverified",
    "missing": "unbacked",
}


def _state(coverage_status: str, assigned: bool) -> str:
    state = COVERAGE_STATE.get(coverage_status, "unbacked")
    if state == "unverified" and assigned:
        return "assigned"
    return state


def _priority(demand: int, state: str) -> int:
    """How much is being said under an area the product cannot yet cite.

    A covered area scores zero however loud it is, because counsel has
    already answered it. An assigned one is discounted rather than
    zeroed: the work is in flight but the gap is still open today.
    """
    weight = {"unbacked": 3, "unverified": 2, "assigned": 1, "covered": 0}[state]
    return demand * weight


def _scope_line(label: str, demand: int, state: str, window_days: int) -> str:
    if state == "covered":
        return f"No request needed. {label} already has a signed-off reference."
    if state == "assigned":
        return (
            f"Already with counsel. {label} came up in {demand} detected allegation(s) "
            f"in {window_days} days, so this one is worth chasing before the others."
        )
    if state == "unverified":
        return (
            f"Ask counsel to confirm the exact official text and effective date for "
            f"{label}. The product holds a reference but may not present it as settled, "
            f"and {demand} detected allegation(s) in {window_days} days fell under it."
        )
    return (
        f"Ask counsel for the controlling text on {label}. Nothing in the library covers "
        f"it and {demand} detected allegation(s) in {window_days} days fell under it, so "
        f"every one of them was answered from a starter card."
    )


def _headline(rows: list[dict], window_days: int) -> str:
    actionable = [row for row in rows if row["priority"] > 0]
    if not actionable:
        if any(row["demand"] for row in rows):
            return "Every legal area being used has a signed-off reference."
        return f"No allegations with a legal dimension were detected in {window_days} days."
    first = actionable[0]
    if first["state"] == "unbacked":
        return (
            f"{first['label']} is the most-used area with nothing behind it: "
            f"{first['demand']} allegation(s) in {window_days} days."
        )
    return (
        f"{first['label']} is the biggest gap: {first['demand']} allegation(s) in "
        f"{window_days} days against a reference counsel has not signed off."
    )


def build_legal_priorities(
    required_coverage: Iterable[dict],
    attack_category_counts: dict,
    open_assignment_keys: Optional[set] = None,
    window_days: int = 30,
) -> dict:
    """Rank the library's known gaps by how much the product needs them.

    ``required_coverage`` is the library's own coverage report, so this
    reads the same supply picture the legal panel shows rather than
    deciding separately what counts as covered.
    """
    assigned_keys = open_assignment_keys or set()

    demand_by_key: dict[str, int] = {}
    for category, count in (attack_category_counts or {}).items():
        key = CATEGORY_TO_COVERAGE.get(category)
        if key:
            demand_by_key[key] = demand_by_key.get(key, 0) + count

    rows = []
    for requirement in required_coverage:
        key = requirement.get("key")
        demand = demand_by_key.get(key, 0)
        state = _state(requirement.get("status", "missing"), key in assigned_keys)
        label = requirement.get("label") or key
        rows.append({
            "key": key,
            "label": label,
            "demand": demand,
            "state": state,
            "priority": _priority(demand, state),
            "reference_count": requirement.get("total_references", 0),
            "signed_off_count": requirement.get("official_or_verified", 0),
            "what_to_ask_counsel": _scope_line(label, demand, state, window_days),
        })

    # Loudest unmet need first. Ties fall back to how weak the supply is,
    # then alphabetically so the list does not shuffle between loads.
    rows.sort(key=lambda row: (-row["priority"], STATE_ORDER[row["state"]], row["label"]))
    rows = rows[:PRIORITY_LIMIT]

    return {
        "window_days": window_days,
        "areas_tracked": len(rows),
        "unbacked_in_use": sum(
            1 for row in rows if row["state"] == "unbacked" and row["demand"]
        ),
        "headline": _headline(rows, window_days),
        "areas": rows,
        "note": (
            "Demand is counted from detected allegation language in the window, not "
            "from legal judgement. This ranks where counsel time would help the "
            "product most; it is not a legal opinion and does not make any area "
            "citable on its own."
        ),
    }
