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


def test_vertical_stack_grids_pin_their_track():
    """A `display: grid` with no declared columns gets one implicit
    `auto` track, and `auto` sizes to the widest child's min-content --
    not to the container. One deploy path in an admin panel made that
    track 53px wider than the panel holding it, and every panel in the
    column moved. `minmax(0, 1fr)` makes the track follow the box."""
    stacks = (
        ".article-list",
        ".stack",
        ".alert-list",
        ".trend-grid",
        ".source-list",
        ".drawer-section",
    )
    unpinned = []
    for selector in stacks:
        block = re.search(
            rf"(?:^|,)\s*{re.escape(selector)}\s*(?:,[^{{]*)?\{{(.*?)\}}",
            STYLES,
            re.S | re.M,
        )
        assert block, f"{selector} has no rule in styles.css"
        body = block.group(1)
        if "display: grid" not in body:
            continue
        if not re.search(r"grid-template-columns:\s*minmax\(\s*0", body):
            unpinned.append(selector)

    assert not unpinned, (
        "These vertical stacks are grids whose single column is free to "
        "grow past its own container: " + ", ".join(unpinned)
    )


def test_the_filter_bar_wraps():
    """The article filter bar carries ten controls at a 190px minimum.
    In one non-wrapping flex row that is 2400px wide; on a 1440px
    laptop seven of the ten sat off the right edge and the whole
    document scrolled sideways to reach them."""
    block = _rule(".filter-row")

    assert re.search(r"flex-wrap:\s*wrap", block), (
        "A row of filters longer than the screen has to wrap, or the "
        "filters past the fold cannot be reached."
    )


def test_slots_that_hold_sentences_are_not_transformed():
    """`text-transform` is for labels. These two slots were given it
    for the short enum values they sometimes hold, and then also
    received generated prose: a strategy line rendered as "Vardar
    Communications Should Frame The Update Around Hristijan Mickoski",
    and an action card's description as 80 characters of 11px capitals.
    Enum values are sentence-cased in `termLabel` instead."""
    sentence_slots = (".response-summary-grid strong", ".persona-action-card span")
    transformed = []
    for selector in sentence_slots:
        for block in re.findall(
            rf"(?:^|,)[^{{}}]*{re.escape(selector)}\s*(?:,[^{{}}]*)?\{{(.*?)\}}",
            STYLES,
            re.S | re.M,
        ):
            if re.search(r"text-transform:\s*(uppercase|capitalize)", block):
                transformed.append(selector)

    assert not transformed, (
        "These slots carry sentences from the API, and uppercase or "
        "capitalize mangles every one of them: "
        + ", ".join(sorted(set(transformed)))
    )


def test_body_text_can_break_an_unbreakable_token():
    """A deploy path, a URL or an entity slug offers nowhere to wrap.
    Without this it keeps its line and leaves the panel, taking the
    page's width with it."""
    block = _rule("body")

    assert re.search(r"overflow-wrap:\s*(break-word|anywhere)", block), (
        "Body text needs a break opportunity of last resort; a single "
        "long path otherwise widens every box that contains it."
    )


def test_headlines_in_a_chooser_get_more_than_one_line():
    """These two lists exist so an operator can pick which article to
    open -- evidence to attach to a client update, a flagged claim to
    confirm. Cut to one line in a narrow column, every row in the
    sample data read "Filipce demands Mickoski resign over ene..." and
    the outlet that told them apart was past the ellipsis."""
    choosers = (".subtle-link", ".attack-review-main a")
    single_line = []
    for selector in choosers:
        block = _rule(selector)
        clamp = re.search(r"-webkit-line-clamp:\s*(\d+)", block)
        if re.search(r"white-space:\s*nowrap", block) or not clamp:
            single_line.append(selector)
        elif int(clamp.group(1)) < 2:
            single_line.append(selector)

    assert not single_line, (
        "A list of headlines to choose between has to show enough of "
        "each one to choose: " + ", ".join(single_line)
    )
