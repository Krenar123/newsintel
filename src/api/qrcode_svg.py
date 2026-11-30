# -*- coding: utf-8 -*-
"""The enrolment QR, as a small SVG, with no new dependency.

A second factor is enrolled by pointing a phone camera at a square.
Until 30 November 2026 the product had no square: `OWNER_ACTIONS` 6e
told the operator to `curl` the setup route and read the
`provisioning_uri` out of the JSON. That is workable for the person
who deployed it and not for a Defence client's press officer, who
signs in on the first morning, is refused every page, and has nowhere
to go.

Drawing it client-side would mean adding a QR library to a frontend
that has five dependencies. Drawing it here means none: reportlab is
already in `requirements.txt` for the PDF exports and carries a QR
encoder. Only the matrix is taken from it -- reportlab's own SVG
renderer emits one `<rect>` per module, which is 60 KB for a string
this long, and the path below is about a tenth of that.

Nothing new crosses the wire. The provisioning URI already travels to
the browser in the setup response; this is the same bytes in a shape
a camera can read.
"""

from __future__ import annotations

from reportlab.graphics.barcode import qr

#: Modules of quiet space around the code. Four is what the spec asks
#: for, and a scanner held over a white page is unreliable with less.
QUIET_ZONE = 4


def _matrix(value: str) -> list[list[bool]]:
    widget = qr.QrCodeWidget(value)
    # The widget sizes its own version; the bounds call is what makes
    # it encode. Reaching for `.qr` before this raises.
    widget.getBounds()
    code = widget.qr
    count = code.getModuleCount()
    return [[bool(code.isDark(row, col)) for col in range(count)]
            for row in range(count)]


def svg(value: str, *, quiet_zone: int = QUIET_ZONE) -> str:
    """One `<svg>` holding one `<path>`: the dark modules, as squares.

    Sized in module units with no width or height, so the page decides
    how big it is and it stays sharp at any of them.
    """
    modules = _matrix(value)
    count = len(modules)
    side = count + quiet_zone * 2

    parts: list[str] = []
    for row, line in enumerate(modules):
        col = 0
        while col < count:
            if not line[col]:
                col += 1
                continue
            # Runs, not squares: a row of eight dark modules is one
            # rectangle in the path instead of eight.
            run = col
            while run < count and line[run]:
                run += 1
            parts.append(
                f"M{col + quiet_zone} {row + quiet_zone}"
                f"h{run - col}v1h-{run - col}z"
            )
            col = run

    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {side} {side}" '
        f'shape-rendering="crispEdges" role="img" '
        f'aria-label="Enrolment QR code">'
        f'<rect width="{side}" height="{side}" fill="#ffffff"/>'
        f'<path d="{"".join(parts)}" fill="#20221f"/>'
        f'</svg>'
    )


__all__ = ["QUIET_ZONE", "svg"]
