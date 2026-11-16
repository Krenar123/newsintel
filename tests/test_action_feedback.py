"""An operator decision has to say what it did.

The shared action helpers -- approving or excluding an article, hiding
an entity, sweeping the flagged ones -- each return a sentence: what
happened, or why it failed. Three buttons in the operator queue called
them from an inline handler and dropped the sentence on the floor.
Excluding an article takes it out of the clusters, the risk scoring and
the client packs, and the operator's only sign that any of it had
happened was the row vanishing, which looks exactly like a list
refetching. A failure looked like nothing at all.

Named handlers are a different matter: one of them discards the
sentence on purpose, with its reasoning written down beside it. This
file watches the inline ones, where there is no room to explain and
nobody reviewing the diff would notice.
"""

import pathlib
import re

FRONTEND = pathlib.Path(__file__).resolve().parents[1] / "frontend" / "src"

# Helpers whose return value is the only feedback the operator gets.
REPORTING_HELPERS = (
    "reviewArticleQuality",
    "bulkExcludeQualityArticles",
    "reviewEntity",
)


def _inline_handlers() -> list[tuple[str, str]]:
    """Every `onClick={...}` whose body is written out in the JSX."""
    found = []
    for path in sorted(FRONTEND.glob("*.tsx")):
        source = path.read_text(encoding="utf-8")
        for match in re.finditer(
            r"onClick=\{(?:async\s*)?\(\s*\)\s*=>\s*(.*?)\}\s*\n", source, re.S
        ):
            found.append((path.name, match.group(1)))
    return found


def test_no_button_drops_what_its_action_reported():
    offenders = []
    for name, body in _inline_handlers():
        for helper in REPORTING_HELPERS:
            if f"{helper}(" not in body:
                continue
            if "await" in body:
                continue
            offenders.append(f"{name}: {' '.join(body.split())[:90]}")

    assert not offenders, (
        "These buttons call an action that returns what it did, and "
        "discard it, so the operator is told nothing and a failure is "
        "indistinguishable from success:\n  " + "\n  ".join(offenders)
    )


def test_the_helpers_still_return_something_to_report():
    """If a helper stopped returning a sentence the test above would
    pass by being vacuous."""
    actions = (FRONTEND / "qualityActions.ts").read_text(encoding="utf-8")
    actions += (FRONTEND / "entityActions.ts").read_text(encoding="utf-8")

    for helper in REPORTING_HELPERS:
        signature = re.search(
            rf"export async function {helper}\((.*?)\): Promise<([^>]+)>",
            actions,
            re.S,
        )
        assert signature, f"{helper} is not an exported async helper any more"
        assert signature.group(2).strip() == "string", (
            f"{helper} no longer returns a sentence to show the operator, "
            "so every call site that reports it is reporting nothing."
        )
