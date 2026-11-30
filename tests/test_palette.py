# -*- coding: utf-8 -*-
"""The palette stays readable when somebody changes it.

Lightened on 30 November 2026 because the owner said the screens sat
too heavy. Lightening a palette moves text and background toward each
other wherever the text is already pale, and two things went under
the line in the course of one afternoon: `--subtle` landed at 4.49:1,
and the sidebar's section labels -- a cool `#8b918a` left over from
the template, at eleven pixels -- were at 2.98:1 and had been since
they were written.

Both were found by measuring the rendered page in a browser. That is
not a thing the suite can do, so this does the next best thing: it
reads the tokens out of the stylesheet and checks the pairs the eye
actually lands on. It will not catch a hard-coded colour in a rule
somewhere -- `#8b918a` was exactly that -- so the second test looks
for those instead, which is the shape of the defect rather than the
instance of it.

WCAG AA: 4.5:1 for normal text, 3:1 for large text and for the
boundary of a control.
"""

import pathlib
import re

import pytest

STYLES = pathlib.Path(__file__).resolve().parents[1] / "frontend/src/styles.css"
AA_NORMAL = 4.5
AA_LARGE = 3.0


def tokens() -> dict[str, str]:
    """Every `--name: #hex` in the `:root` block."""
    text = STYLES.read_text(encoding="utf-8")
    root = text[text.index(":root {"):text.index("\n}", text.index(":root {"))]
    return {
        name: value
        for name, value in re.findall(r"--([a-z0-9-]+):\s*(#[0-9a-fA-F]{6})\s*;", root)
    }


def luminance(value: str) -> float:
    value = value.lstrip("#")
    channels = [int(value[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    adjusted = [
        c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
        for c in channels
    ]
    return 0.2126 * adjusted[0] + 0.7152 * adjusted[1] + 0.0722 * adjusted[2]


def contrast(foreground: str, background: str) -> float:
    first, second = luminance(foreground), luminance(background)
    high, low = max(first, second), min(first, second)
    return (high + 0.05) / (low + 0.05)


#: (foreground token, background token, minimum, what it is).
PAIRS = [
    ("ink", "canvas", AA_NORMAL, "body text on paper"),
    ("ink", "panel", AA_NORMAL, "body text on a panel"),
    ("ink", "sidebar", AA_NORMAL, "sidebar text"),
    ("ink", "sunken", AA_NORMAL, "text on a sunken block"),
    ("muted", "canvas", AA_NORMAL, "secondary text on paper"),
    ("muted", "panel", AA_NORMAL, "secondary text on a panel"),
    ("muted", "sunken", AA_NORMAL, "secondary text on a sunken block"),
    ("subtle", "canvas", AA_NORMAL, "the palest text, on paper"),
    ("subtle", "sidebar", AA_NORMAL, "the palest text, in the sidebar"),
    ("accent-600", "canvas", AA_NORMAL, "accent text on paper"),
    ("accent-600", "panel", AA_NORMAL, "accent text on a panel"),
    ("critical-600", "critical-50", AA_NORMAL, "a critical pill"),
    ("warn-600", "warn-50", AA_NORMAL, "a warning pill"),
    ("ok-600", "ok-50", AA_NORMAL, "an ok pill"),
    ("info-600", "info-50", AA_NORMAL, "an info pill"),
    # The two status words in the sidebar, which used to be pastels
    # left over from a dark sidebar that no longer exists.
    ("ok-600", "sidebar", AA_NORMAL, "a connected status"),
    ("critical-600", "sidebar", AA_NORMAL, "an offline status"),
]

# Deliberately not asserted: `--line-strong` against the paper. It is
# a hairline divider and the edge of an input, and 1.4.11 asks 3:1
# only of a boundary that is *required* to identify a control. These
# inputs are identified by a white fill and a label above them, and
# forcing a 3:1 border would put a hard grey rule round every field
# -- which is the weight this palette was lightened to lose. It
# measured 1.53:1 before the lightening and 1.38:1 after, so nothing
# regressed here; the rule simply does not apply.


@pytest.mark.parametrize(
    "foreground,background,minimum,what",
    PAIRS,
    ids=[row[3].replace(" ", "-") for row in PAIRS],
)
def test_the_palette_is_readable(foreground, background, minimum, what):
    palette = tokens()
    for name in (foreground, background):
        assert name in palette, f"--{name} is gone from :root"

    ratio = contrast(palette[foreground], palette[background])

    assert ratio >= minimum, (
        f"{what}: --{foreground} {palette[foreground]} on --{background} "
        f"{palette[background]} is {ratio:.2f}:1, below {minimum}:1"
    )


def test_white_on_the_primary_action_is_readable():
    """The one place white text is used on a colour."""
    palette = tokens()

    ratio = contrast("#ffffff", palette["accent-600"])

    assert ratio >= AA_NORMAL, (
        f"white on --accent-600 {palette['accent-600']} is {ratio:.2f}:1"
    )


def test_no_rule_invents_a_text_colour_outside_the_palette():
    """How the sidebar labels got to 2.98:1 and stayed there.

    A `color:` with a hex in it is a colour nobody chose from the
    ramp and nobody re-checks when the ramp moves. Severity and brand
    hexes belong in `:root`; everything else should name a token.
    """
    text = STYLES.read_text(encoding="utf-8")
    root_end = text.index("\n}", text.index(":root {"))
    body = text[root_end:]

    loose = sorted(set(re.findall(r"^\s*color:\s*(#[0-9a-fA-F]{3,8})\s*;", body, re.M)))
    allowed = {"#ffffff", "#fff"}

    assert not (set(loose) - allowed), (
        "text colours written as hex outside :root, which no palette "
        f"change will re-check: {sorted(set(loose) - allowed)}"
    )


def test_the_accent_is_still_one_hue():
    """Section 1's rule, and the owner's: one accent, spent on the
    single primary action. A second brand hue creeping into the ramp
    is the generated-template look coming back."""
    palette = tokens()
    accents = [value for name, value in palette.items() if name.startswith("accent-")]

    assert len(accents) >= 5
    hues = set()
    for value in accents:
        red, green, blue = (int(value.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4))
        # Terracotta: red leads, green sits between, blue trails.
        hues.add(red >= green >= blue)
    assert hues == {True}, f"the accent ramp is not one hue: {accents}"
