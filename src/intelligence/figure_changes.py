"""What changed about a political figure since they last looked.

Everything this role needs already existed, and all of it was present
tense. The dashboard said who is attacking them and how badly, ranked by
severity, which puts last week's large story above this morning's new
one -- the same ordering fault the agency desk had, in a role where the
consequence is different. An agency ranks accounts. A figure watches one
name, and their question is not "how bad" but "is this new".

It decides what they do next. A returning accusation has to be answered
consistently with whatever was said the first time, because a changed
line becomes the story on its own. A new one has no earlier statement to
contradict, so the first response sets the line. Severity cannot tell
those apart; only a comparison with the window before can.

So the report is organised by line of attack rather than by article or
by source: each theme, whether it is new, returning, spreading or gone
quiet, who is making it, where it is appearing, and which of those
attackers and outlets were not there before. Counts stay small for one
name, so it names names instead of summing them.

Attacker extraction is precision-tuned but not certain, so every named
attacker carries the detection confidence that produced it and the note
says to read the article before answering a person by name.
"""

import datetime
from typing import Iterable, Optional

from src.models.database import Client, ClientType

LINE_LIMIT = 12

# An attacker or outlet named below this is reported as part of the
# theme but never as a headline fact, because answering the wrong person
# by name is worse than answering the theme.
NAMING_CONFIDENCE = 0.6

STATE_ORDER = {"new": 0, "escalating": 1, "recurring": 2, "quiet": 3}


def defends_one_name(client: Client) -> bool:
    """Whether this client is the person the coverage is about."""
    return client.client_type == ClientType.POLITICAL_FIGURE


def _details(risk_items: Iterable[dict]) -> list[dict]:
    return [
        detail
        for item in risk_items
        for detail in (item.get("attack_details") or [])
    ]


def _by_theme(details: Iterable[dict]) -> dict[str, list[dict]]:
    """Group attack detections by the accusation language they used."""
    themes: dict[str, list[dict]] = {}
    for detail in details:
        for category in detail.get("categories") or []:
            themes.setdefault(category, []).append(detail)
    return themes


def _named(details: Iterable[dict], field: str) -> list[str]:
    """Distinct non-empty values, in first-seen order."""
    seen: dict[str, None] = {}
    for detail in details:
        value = detail.get(field)
        if value:
            seen.setdefault(value, None)
    return list(seen)


def _confident_attackers(details: Iterable[dict]) -> list[str]:
    return _named(
        [d for d in details if (d.get("confidence") or 0) >= NAMING_CONFIDENCE],
        "attacker",
    )


def _latest(details: list[dict]) -> Optional[dict]:
    dated = [d for d in details if d.get("published_at")]
    if not dated:
        return details[0] if details else None
    return max(dated, key=lambda d: d["published_at"])


def _state(current: list[dict], previous: list[dict], new_outlets: list[str]) -> str:
    if not current:
        return "quiet"
    if not previous:
        return "new"
    if len(current) > len(previous) or new_outlets:
        return "escalating"
    return "recurring"


def _what_it_means(state: str, days: int, line: dict) -> str:
    theme = line["theme"].replace("_", " ")
    if state == "new":
        return (
            f"Nothing in the previous {days} days used {theme} language. There is no "
            f"earlier statement to stay consistent with, so the first response sets "
            f"the line."
        )
    if state == "escalating":
        spread = (
            f" It has reached {', '.join(line['new_outlets'])}, which had not carried it before."
            if line["new_outlets"] else
            f" It is running at {line['article_count']} items against {line['previous_article_count']} before."
        )
        return (
            f"This was already running and is getting louder.{spread} Check what was "
            f"said last time before adding to it."
        )
    if state == "recurring":
        return (
            f"The same {theme} line as the previous {days} days, at a similar level. "
            f"Answer it the way it was answered before; a changed line becomes the story."
        )
    return (
        f"No {theme} coverage this window, after {line['previous_article_count']} item(s) "
        f"before. Nothing to answer unless it returns."
    )


def _headline(lines: list[dict], days: int) -> str:
    if not lines:
        return f"No attack language matched in the last {days} days."
    new = [line for line in lines if line["state"] == "new"]
    escalating = [line for line in lines if line["state"] == "escalating"]
    if new:
        first = new[0]
        where = f" from {', '.join(first['outlets'][:2])}" if first["outlets"] else ""
        themes = ", ".join(line["theme"].replace("_", " ") for line in new[:2])
        return f"New line of attack this period: {themes}{where}."
    if escalating:
        first = escalating[0]
        return (
            f"Nothing new, but {first['theme'].replace('_', ' ')} is spreading: "
            f"{first['article_count']} items against {first['previous_article_count']} before."
        )
    active = [line for line in lines if line["state"] != "quiet"]
    if active:
        return (
            f"No new lines of attack. {len(active)} continuing at the same level as "
            f"the previous {days} days."
        )
    return f"Everything tracked has gone quiet in the last {days} days."


def build_attack_change_report(
    current_items: list[dict],
    previous_items: list[dict],
    days: int,
) -> dict:
    """Compare this window's attack language against the one before it.

    Both arguments are watchlist risk items as the dashboard builds them,
    so this reads the same detections the rest of the product shows
    rather than running its own and disagreeing with them.
    """
    current = _by_theme(_details(current_items))
    previous = _by_theme(_details(previous_items))

    lines = []
    for theme in dict.fromkeys([*current, *previous]):
        now = current.get(theme, [])
        before = previous.get(theme, [])
        outlets = _named(now, "reported_by")
        previous_outlets = _named(before, "reported_by")
        new_outlets = [name for name in outlets if name not in previous_outlets]
        attackers = _confident_attackers(now)
        previous_attackers = _confident_attackers(before)
        latest = _latest(now) or _latest(before)
        line = {
            "theme": theme,
            "article_count": len(now),
            "previous_article_count": len(before),
            "outlets": outlets,
            "new_outlets": new_outlets,
            "attackers": attackers,
            "new_attackers": [name for name in attackers if name not in previous_attackers],
            "latest_headline": (latest or {}).get("title"),
            "latest_url": (latest or {}).get("url"),
            "latest_source": (latest or {}).get("reported_by"),
            "latest_published_at": (latest or {}).get("published_at"),
        }
        line["state"] = _state(now, before, new_outlets)
        line["what_it_means"] = _what_it_means(line["state"], days, line)
        lines.append(line)

    lines.sort(key=lambda line: (
        STATE_ORDER[line["state"]],
        -line["article_count"],
        -len(line["new_outlets"]),
    ))
    lines = lines[:LINE_LIMIT]

    return {
        "window_days": days,
        "lines_tracked": len(lines),
        "new_lines": sum(1 for line in lines if line["state"] == "new"),
        "escalating_lines": sum(1 for line in lines if line["state"] == "escalating"),
        "recurring_lines": sum(1 for line in lines if line["state"] == "recurring"),
        "quiet_lines": sum(1 for line in lines if line["state"] == "quiet"),
        "headline": _headline(lines, days),
        "note": (
            f"This compares the last {days} days against the {days} before them, using "
            f"the same attack-language detection as the rest of the workspace. Attacker "
            f"names are only listed when the detection was at least "
            f"{int(NAMING_CONFIDENCE * 100)}% confident, and they are still a reading of "
            f"the text: open the article before answering anyone by name."
        ),
        "lines": lines,
    }
