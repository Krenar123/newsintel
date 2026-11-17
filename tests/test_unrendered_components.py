"""A component nobody renders is worse than no component.

Three whole components -- 258 lines, one of them a 209-line political
figure dashboard -- sat in App.tsx with no call site anywhere, and every
build was green. Unreachable UI reads as current: a reviewer looking for
how the figure dashboard counts attacks finds it there, in code that has
not been on a screen in months, and the bug it carried (it summed
attack counts across watchlist items, double-counting every article that
matched two of them) survived every review of the actual screen.

`noUnusedLocals` would catch the declaration case, but the project has
~44 other unused locals to clear before that flag can be turned on, and
three of them are a feature regression somebody has to decide about
rather than a cleanup. Until then this is the guard.
"""

import pathlib
import re

FRONTEND = pathlib.Path(__file__).resolve().parents[1] / "frontend" / "src"
SOURCES = sorted(FRONTEND.glob("*.tsx"))

DECLARATION = re.compile(
    r"^(?:export\s+)?(?:function|const)\s+([A-Z][A-Za-z0-9_]*)\s*[({=]",
    re.MULTILINE,
)

#: Panels that briefingPanels.tsx exports and nothing renders. They went
#: dark in 65b42eb ("Move press preparation out of App.tsx"), which moved
#: them into their own module and left App.tsx importing them without ever
#: placing them in JSX -- so press preparation and the saved-briefing
#: board stopped appearing while all their state and handlers stayed in
#: App.tsx. Restoring them or retiring them is a product decision, not a
#: cleanup, so they are pinned here rather than deleted. The point of the
#: pin is that the list cannot grow quietly.
KNOWN_UNRENDERED = {
    "PressPrepRunway",
    "SavedBriefingBoard",
    "SavedBriefingDetail",
}


def _declared_components() -> dict[str, str]:
    """Every `Name`-cased declaration, mapped to the file it lives in.

    Components are the thing worth guarding: a helper with no caller is
    tidy-up, but a panel with no caller is a feature the user cannot see.
    """
    found = {}
    for path in SOURCES:
        for match in DECLARATION.finditer(path.read_text(encoding="utf-8")):
            found[match.group(1)] = path.name
    return found


def _reference_counts() -> dict[str, int]:
    """How many times each name appears across the whole frontend."""
    text = "\n".join(
        path.read_text(encoding="utf-8")
        for path in sorted(FRONTEND.rglob("*.ts*"))
    )
    counts = {}
    for name in _declared_components():
        counts[name] = len(re.findall(rf"\b{re.escape(name)}\b", text))
    return counts


def test_no_component_is_declared_and_never_referenced():
    """A single mention is the declaration itself and nothing else."""
    declared = _declared_components()
    counts = _reference_counts()
    orphans = {
        name: declared[name]
        for name, count in counts.items()
        if count <= 1 and name not in KNOWN_UNRENDERED
    }
    assert not orphans, (
        "declared and never referenced -- either render it or delete it: "
        f"{orphans}"
    )


def test_the_pinned_regression_has_not_grown():
    """The known-dark panels stay exactly three.

    If one of them comes back on screen, take it off the list. If a
    fourth joins them, that is a new regression and wants its own look,
    not a quiet edit to this set.
    """
    counts = _reference_counts()
    still_dark = {name for name in KNOWN_UNRENDERED if counts.get(name, 0) <= 1}
    assert still_dark == KNOWN_UNRENDERED, (
        "the pinned set no longer matches what is actually unrendered: "
        f"still dark {sorted(still_dark)}, pinned {sorted(KNOWN_UNRENDERED)}"
    )


def test_the_political_figure_command_centre_is_gone():
    """The component that double-counted attacks is not back.

    It summed `attack_count` over every risk item, so one article
    matching both a figure and a topic he is tangled in counted twice,
    and the tile reading "Attacks" could print a larger number than the
    "Mentions" tile beside it.
    """
    app = (FRONTEND / "App.tsx").read_text(encoding="utf-8")
    assert "PersonaCommandCenter" not in app
    assert "risk_items.reduce" not in app, (
        "summing a per-item count across risk items counts shared articles "
        "once per item that matched them"
    )
