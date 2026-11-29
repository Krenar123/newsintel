"""Fixtures move with the calendar, or they are not tests.

Five tests in this suite passed on the day they were written and
failed nine days later. Nothing in the application had changed: the
fixtures seeded articles at a literal date and the endpoints query a
window measured from now, so the data simply aged out of the window.

That failure mode is worse than no test. It fails for a reason that
is not in the code, on a day nobody chose, and it teaches whoever
sees it that the suite is flaky and can be ignored.

So a fixture that represents "when this happened" is built from
``utc_now()``. A literal date is still right where the date itself is
the subject -- an entity's history across named months, a law's
in-force range, an ordering within one fixed window -- which is why
this checks the pattern rather than banning the type.
"""

import ast
import pathlib

import pytest

TESTS = pathlib.Path(__file__).parent

# A literal date is the point in these: the month-by-month history
# shapes, statute in-force ranges, and corroboration orderings are
# about particular dates, not about how long ago they were.
ABOUT_THE_DATE_ITSELF = {
    "test_entity_history.py",
    "test_legal_articles.py",
    "test_citation_corroboration.py",
    "test_api_authorization_live.py",
    "test_fixtures_travel.py",
    # Module-level NOW feeds pure functions that take it as an
    # argument; the API fixture in the same file already uses
    # utc_now(), so nothing here is measured against a real clock.
    "test_review_backlog.py",
}

# Names a fixture gives to "now". Matched without regard to case: the
# set held "FIRST" and the fixture that aged out on 29 November 2026
# wrote `first = datetime.datetime(2026, 10, 30, 9, 0, 0)`, four hours
# before the thirty-day window moved past it and three tests went red
# on a branch whose release gate had been green that morning. A guard
# that reads one spelling of a name is a guard against one spelling.
NOW_NAMES = {
    "now", "base", "today", "start", "first", "when", "published",
    "anchor", "moment", "since",
}


def _literal_now_anchors(path: pathlib.Path) -> list[str]:
    """Assignments like ``now = datetime.datetime(2026, 10, 31)``."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.Assign, ast.AnnAssign)):
            continue
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        names = {
            target.id for target in targets if isinstance(target, ast.Name)
        }
        matched = {name for name in names if name.lower() in NOW_NAMES}
        if not matched:
            continue
        value = node.value
        if not isinstance(value, ast.Call):
            continue
        call = ast.unparse(value.func)
        if not call.endswith("datetime.datetime") and not call.endswith("datetime"):
            continue
        if value.args and isinstance(value.args[0], ast.Constant):
            name = sorted(matched)[0]
            found.append(f"line {node.lineno}: {name} = {ast.unparse(value)}")
    return found


def _drives_the_api(path: pathlib.Path) -> bool:
    """Only a test that goes through the application can age out.

    A unit test that passes its own ``now`` into the function under
    test is deterministic and better off for it; the rot comes from
    seeding at one date and querying through code that reads the
    real clock.
    """
    return "TestClient" in path.read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "path",
    sorted(
        path for path in TESTS.glob("test_*.py")
        if path.name not in ABOUT_THE_DATE_ITSELF and _drives_the_api(path)
    ),
    ids=lambda path: path.name,
)
def test_a_fixture_does_not_pin_now_to_a_literal_date(path):
    anchors = _literal_now_anchors(path)

    assert not anchors, (
        f"{path.name} builds 'now' from a literal date, so it will pass today "
        f"and fail once the window moves past it. Use utc_now(), or add the "
        f"file to ABOUT_THE_DATE_ITSELF if the date is the subject.\n  "
        + "\n  ".join(anchors)
    )


def test_the_detector_sees_a_pinned_fixture():
    """The check above is worth only as much as its detector."""
    sample = TESTS / "_pinned_sample.py"
    sample.write_text(
        "import datetime\n"
        "now = datetime.datetime(2026, 10, 31, 12, 0, 0)\n",
        encoding="utf-8",
    )
    try:
        assert _literal_now_anchors(sample)
    finally:
        sample.unlink()


def test_the_detector_passes_a_clock_anchored_fixture():
    sample = TESTS / "_anchored_sample.py"
    sample.write_text(
        "from src.clock import utc_now\n"
        "now = utc_now()\n",
        encoding="utf-8",
    )
    try:
        assert _literal_now_anchors(sample) == []
    finally:
        sample.unlink()


def test_the_detector_does_not_care_about_the_case_of_the_name():
    """The hole this guard actually had.

    `NOW_NAMES` held "FIRST" and the fixture wrote `first`, so the
    journalist desk pinned its coverage to 30 October 2026 and the
    check walked past it. It aged out of a thirty-day window on the
    morning of 29 November, four hours after a release gate had
    reported the suite green.
    """
    sample = TESTS / "_cased_sample.py"
    sample.write_text(
        "import datetime\n"
        "first = datetime.datetime(2026, 10, 30, 9, 0, 0)\n",
        encoding="utf-8",
    )
    try:
        assert _literal_now_anchors(sample)
    finally:
        sample.unlink()
