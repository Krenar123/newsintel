"""The charts and the stylesheet have to agree on the colours.

Recharts writes its colours into SVG presentation attributes, which
do not resolve `var(--x)`, so the chart palette lives in TypeScript
as literals while everything else lives in CSS custom properties.
Two copies of a palette drift, and the drift is invisible: a chart
keeps rendering, just in last season's colours.

Before this file the product had exactly that -- a six-colour chart
array that shared nothing with the stylesheet, including a violet
that appeared in no other part of the interface.
"""

import pathlib
import re

import pytest

FRONTEND = pathlib.Path(__file__).resolve().parents[1] / "frontend" / "src"
STYLES = (FRONTEND / "styles.css").read_text(encoding="utf-8")
THEME = (FRONTEND / "chartTheme.ts").read_text(encoding="utf-8")


def _css_token(name: str) -> str:
    match = re.search(rf"--{name}:\s*(#[0-9a-fA-F]{{3,8}})\s*;", STYLES)
    assert match, f"--{name} is not defined in styles.css"
    return match.group(1).lower()


def _theme_series() -> list[str]:
    block = re.search(r"export const SERIES = \[(.*?)\] as const;", THEME, re.S)
    assert block, "SERIES is not declared in chartTheme.ts"
    return [value.lower() for value in re.findall(r'"(#[0-9a-fA-F]{6})"', block.group(1))]


def _theme_const(name: str) -> str:
    match = re.search(rf'export const {name} = "(#[0-9a-fA-F]{{3,8}})";', THEME)
    assert match, f"{name} is not declared in chartTheme.ts"
    return match.group(1).lower()


@pytest.mark.parametrize("index", range(1, 7))
def test_each_series_colour_matches_the_stylesheet(index):
    assert _theme_series()[index - 1] == _css_token(f"series-{index}"), (
        f"chartTheme SERIES[{index - 1}] and --series-{index} have drifted."
    )


def test_there_are_exactly_six_series_colours():
    """Past six, a seventh series folds into "other" rather than
    getting a new hue invented for it."""
    assert len(_theme_series()) == 6


def test_the_primary_series_is_the_first_of_the_shared_palette():
    """Magnitude charts use one hue, derived from SERIES rather than
    written out again.

    It used to be asserted against the brand colour, which worked only
    because the accent and the first series happened to be the same
    evergreen. The accent became terracotta on 27 November; the series
    palette did not follow it, deliberately, because one accent spent
    on every bar of every chart is no longer an accent.
    """
    assert "export const SERIES_PRIMARY = SERIES[0];" in THEME
    assert _theme_series()[0] == _css_token("series-1")


def test_the_gridline_is_warm_like_the_canvas():
    """It was a cool blue-grey sitting on warm paper."""
    grid = _theme_const("GRID")
    red, green, blue = (int(grid[index:index + 2], 16) for index in (1, 3, 5))

    assert red >= blue, f"{grid} is cooler than the canvas it sits on"


def test_no_chart_keeps_its_own_colour_literals():
    """A hex in a chart is a colour nothing else in the product
    agreed to."""
    offenders = []
    for path in FRONTEND.glob("*.tsx"):
        source = path.read_text(encoding="utf-8")
        for match in re.finditer(
            r'(?:stroke|fill)="(#[0-9a-fA-F]{3,8})"', source
        ):
            offenders.append(f"{path.name}: {match.group(0)}")

    assert not offenders, (
        "Chart colours belong in chartTheme.ts so one palette decides them:\n  "
        + "\n  ".join(offenders)
    )
