"""One field, one shape.

`recommendations` and `recommended_actions` are the same thing from
different endpoints: a list of sentences telling an operator what to do
next. Between them they were rendered four ways in the same product --
amber pills in a row of buttons, an unlabelled `<ul>`, a run of grey
paragraphs, and once as the caption of a metric tile about something
else entirely. A reader had to work out which grammar they were in
before they could read the advice.

`Recommendations` in ui.tsx is the one shape. These tests fail when a
panel invents a second one.
"""

import pathlib
import re

FRONTEND = pathlib.Path(__file__).resolve().parents[1] / "frontend" / "src"
SOURCES = sorted(FRONTEND.glob("*.tsx"))

ADVICE_FIELDS = ("recommendations", "recommended_actions")


def _jsx_blocks(text: str, field: str) -> list[str]:
    """Each `.map(...)` that walks an advice list, with its body."""
    blocks = []
    for match in re.finditer(rf"\.{field}[^;<>{{}}]*?\.map\(", text):
        start = match.start()
        depth, index = 0, match.end() - 1
        while index < len(text):
            if text[index] == "(":
                depth += 1
            elif text[index] == ")":
                depth -= 1
                if depth == 0:
                    break
            index += 1
        blocks.append(text[start:index])
    return blocks


def test_advice_is_never_rendered_as_a_row_of_pills():
    """A pill is a status: short, coloured, and in the same row as the
    buttons. Four panels put whole sentences in gold ones, which made
    the advice look like something to click."""
    offenders = []
    for path in SOURCES:
        text = path.read_text(encoding="utf-8")
        for field in ADVICE_FIELDS:
            for block in _jsx_blocks(text, field):
                if "<Pill" in block:
                    offenders.append(f"{path.name}: {field}")

    assert not offenders, (
        "These render advice sentences as pills instead of using the "
        "Recommendations component: " + ", ".join(sorted(set(offenders)))
    )


def test_advice_is_never_hand_rolled_as_a_list():
    """The other half of the split: six panels mapped the same field
    into `<li>` or `<p>` with their own heading, each slightly
    different from the next."""
    offenders = []
    for path in SOURCES:
        text = path.read_text(encoding="utf-8")
        for field in ADVICE_FIELDS:
            for block in _jsx_blocks(text, field):
                if re.search(r"<(li|p)\b", block):
                    offenders.append(f"{path.name}: {field}")

    assert not offenders, (
        "These build their own list markup for advice rather than "
        "rendering <Recommendations items={...} />: "
        + ", ".join(sorted(set(offenders)))
    )


def test_advice_is_not_borrowed_as_a_caption_for_something_else():
    """The daily brief's top-entity tile showed the entity's name and,
    underneath it, `recommended_actions[0]` -- a brief-wide sentence
    reading as if it were about that entity."""
    offenders = []
    for path in SOURCES:
        text = path.read_text(encoding="utf-8")
        for field in ADVICE_FIELDS:
            if re.search(rf"\.{field}\s*\[\s*\d+\s*\]", text):
                offenders.append(f"{path.name}: {field}")

    assert not offenders, (
        "A single item plucked out of an advice list is a sentence "
        "written for the whole panel, used as a caption for one part "
        "of it: " + ", ".join(sorted(set(offenders)))
    )


def test_the_component_the_others_defer_to_still_exists():
    """Without it the tests above pass by having nothing to compare."""
    ui = (FRONTEND / "ui.tsx").read_text(encoding="utf-8")

    assert "export function Recommendations(" in ui
    assert 'className="advice"' in ui

    users = [
        path.name
        for path in SOURCES
        if "<Recommendations" in path.read_text(encoding="utf-8")
    ]
    assert len(users) >= 8, (
        f"Only {len(users)} panels render advice through the shared "
        "component; the rest have gone back to spelling it out."
    )


def test_the_persona_metric_tile_names_its_own_number():
    """The tile showed `metrics.matched_articles` under a label chosen
    per persona: "Research leads", "Press prep", "Client issues",
    "Exposure", "Digest items". Six of the seven named something the
    number was not -- a journalist read "Research leads 9" with nine
    matched articles and no leads -- while the strip directly above it
    already said "Articles 9"."""
    workspaces = (FRONTEND / "clientWorkspaces.tsx").read_text(encoding="utf-8")

    assert "primaryMetric" not in workspaces, (
        "primaryMetric is back: a per-persona word placed over the "
        "matched-article count, which is not what any of those words mean."
    )

    tile = re.search(
        r'<article className="persona-metric-card">\s*<span>([^<]*)</span>\s*'
        r"<strong>\{clientDash\.metrics\.matched_articles\}</strong>",
        workspaces,
    )
    assert tile, "the matched-articles tile is gone or rebuilt"
    assert tile.group(1).strip().lower() == "matched articles", (
        f"The tile over matched_articles is labelled {tile.group(1)!r}, "
        "which is not what the number counts."
    )
