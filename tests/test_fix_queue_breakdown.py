"""The operator queue's tiles have to add up to its badge.

The panel used to fetch its three tiles from three other endpoints
while the badge and the list came from the queue. One of those
queries asked only about scraped articles, and the queue counts every
ingestion method, so an operator saw "0 article quality items to
approve or exclude" directly above twenty-five of them, each with its
own Approve and Exclude button. The other two tiles covered three of
the queue's five kinds of work, leaving thirty-six of sixty-one items
described by no tile at all.

The tiles now read the queue's own `by_area`, which makes them add up
by construction. What construction cannot guarantee is that a new
kind of queue item gets a tile: add one in the backend, say nothing
in the frontend, and it vanishes from the breakdown while still
counting towards the badge. That is what this file watches.
"""

import ast
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[1]
PANELS = (ROOT / "frontend" / "src" / "adminOpsPanels.tsx").read_text(encoding="utf-8")


def _areas_the_backend_emits() -> set[str]:
    """Every `area` passed to add_item inside _operations_fix_queue."""
    tree = ast.parse((ROOT / "src" / "api" / "main.py").read_text(encoding="utf-8"))
    builder = next(
        node for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef) and node.name == "_operations_fix_queue"
    )
    areas = set()
    for node in ast.walk(builder):
        if not isinstance(node, ast.Call):
            continue
        if not (isinstance(node.func, ast.Name) and node.func.id == "add_item"):
            continue
        # add_item(priority, area, title, detail, action, **extra)
        area = node.args[1] if len(node.args) > 1 else None
        assert isinstance(area, ast.Constant) and isinstance(area.value, str), (
            "An add_item call passes a computed area, so this test can no "
            "longer tell which areas exist. Pass a literal."
        )
        areas.add(area.value)
    return areas


def _areas_the_panel_captions() -> set[str]:
    block = re.search(
        r"const FIX_QUEUE_AREAS[^=]*=\s*\[(.*?)\];", PANELS, re.S
    )
    assert block, "FIX_QUEUE_AREAS is not declared in adminOpsPanels.tsx"
    return set(re.findall(r'area:\s*"([a-z_]+)"', block.group(1)))


def test_every_kind_of_queue_item_has_a_tile():
    backend = _areas_the_backend_emits()
    panel = _areas_the_panel_captions()

    missing = sorted(backend - panel)

    assert not missing, (
        "These queue areas count towards the badge but have no tile, so "
        "the breakdown silently stops adding up to it: " + ", ".join(missing)
    )


def test_the_panel_captions_nothing_the_queue_cannot_produce():
    """A caption for an area that no longer exists is a tile that can
    never appear -- dead code that reads like a feature."""
    backend = _areas_the_backend_emits()
    panel = _areas_the_panel_captions()

    stale = sorted(panel - backend)

    assert not stale, (
        "The panel has captions for queue areas the backend never emits: "
        + ", ".join(stale)
    )


def test_the_tiles_read_the_queue_and_not_a_second_source():
    """The defect was two sources of truth for one number, not the
    arithmetic. A tile fed by its own query can disagree with the badge
    again however carefully the captions are kept in step."""
    signature = re.search(
        r"export function PostIngestionCleanupPanel\(\{(.*?)\}:", PANELS, re.S
    )
    assert signature, "PostIngestionCleanupPanel has changed shape"

    props = {name.strip() for name in signature.group(1).split(",") if name.strip()}

    assert props == {"opsFixQueue", "onSourceDrilldown"}, (
        "The cleanup panel takes props beyond the queue it displays, which "
        f"is how the tiles came to contradict the badge: {sorted(props)}"
    )
