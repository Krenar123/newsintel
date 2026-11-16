"""Invariants the stylesheet has to keep, which nothing else checks.

A broken rule in CSS does not raise. It renders -- just wrong, and
often only on the one screen nobody opened during review. Each test
here stands for a defect that shipped and was found by looking at the
running interface rather than by running the suite.
"""

import pathlib
import re

FRONTEND = pathlib.Path(__file__).resolve().parents[1] / "frontend" / "src"
STYLES = (FRONTEND / "styles.css").read_text(encoding="utf-8")


def _rule(selector: str) -> str:
    """The declaration block for an exact selector, at the top level."""
    pattern = re.compile(
        rf"^{re.escape(selector)}\s*\{{(.*?)\}}", re.S | re.M
    )
    match = pattern.search(STYLES)
    assert match, f"{selector} has no rule in styles.css"
    return match.group(1)


def test_every_custom_property_used_is_defined():
    """`var(--green-800)` on an undefined token is not an error; the
    declaration is simply dropped and the element keeps whatever it
    inherited. A caption written to be dark green stayed grey and
    nothing said so."""
    defined = set(re.findall(r"^\s*(--[a-z0-9-]+)\s*:", STYLES, re.M))
    used = set(re.findall(r"var\(\s*(--[a-z0-9-]+)", STYLES))

    missing = sorted(used - defined)

    assert not missing, (
        "These custom properties are used but never defined, so every "
        "declaration that reads them is silently discarded: "
        + ", ".join(missing)
    )


def test_the_emphasised_metric_tile_claims_no_verdict():
    """`accent` marks the tile to read first. Nearly every call site
    marks a backlog -- escalations needing action, sources needing
    attention, legal references due for review -- and the tile was
    filled with the brand green, which everywhere else in this product
    means healthy. Emphasis may say "start here"; it may not say the
    number is good news."""
    block = _rule(".metric.accent")
    verdict_tokens = re.findall(
        r"var\(\s*(--(?:green|critical|warn|ok|teal|gold)[a-z0-9-]*)", block
    )

    assert not verdict_tokens, (
        "A metric tile does not know whether its own number is good or "
        "bad, so accent emphasis must be neutral. Found: "
        + ", ".join(sorted(set(verdict_tokens)))
    )


def test_one_column_grids_pin_their_spanning_children():
    """`grid-column: span 2` inside a one-column grid is not ignored.
    It creates a second, implicit column, and every sibling without a
    span is then auto-placed into one half. The client dashboard was
    built this way: for every client that is not a political figure
    the snapshot tiles rendered 93px wide, their labels broken one
    letter per line, and the workspace tabs took two thirds of the
    width. `1 / -1` spans the row that exists instead of conjuring a
    track."""
    for container in (".client-dashboard", ".persona-workspace-shell"):
        tracks = re.search(
            r"grid-template-columns:\s*([^;]+);", _rule(container)
        )
        assert tracks, f"{container} declares no columns"

        spans_pinned = re.search(
            rf"{re.escape(container)}\s*>\s*\.span-2\b[^{{]*\{{[^}}]*"
            r"grid-column:\s*1\s*/\s*-1",
            STYLES,
            re.S,
        )
        assert spans_pinned, (
            f"{container} is a one-column grid ({tracks.group(1).strip()}) "
            f"and its span-2 children are not pinned to `1 / -1`, so each "
            f"one invents a phantom second column and scatters its siblings."
        )
