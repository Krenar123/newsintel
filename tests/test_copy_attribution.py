"""Attribution has to survive the clipboard.

The product's own rule is that original URLs are opened before public
use. A client copies the daily brief into an email to their comms team
and that rule has to travel with the text, or it ends at the copy
button: the paste named outlets and dates but carried no links, and
the summary above it now quotes an article with nothing tying the
quote to the outlet that said it.

The response pack's copy already did this correctly. These are the two
that did not.
"""

import re

import pytest

from src.api.main import (
    _client_brief_copy_text,
    _entity_brief_copy_text,
    _evidence_copy_lines,
)

EVIDENCE = [
    {
        "claim": "Questions raised over the road tender",
        "source_name": "Telma",
        "published_at": "2026-10-28",
        "url": "https://telma.test/tender",
    },
    {
        "claim": "Deadline reportedly moved",
        "source_name": "Sitel",
        "published_at": "2026-10-27",
        "url": "https://sitel.test/deadline",
    },
]


def test_each_evidence_line_carries_a_label_and_a_link():
    lines = _evidence_copy_lines(EVIDENCE, 5, "- none")

    assert lines[0].startswith("- [S1] Questions raised over the road tender")
    assert "https://telma.test/tender" in lines[0]
    assert lines[1].startswith("- [S2]")


def test_a_missing_url_is_stated_rather_than_left_blank():
    """A trailing space tells the reader nothing. "(no URL stored)"
    tells them the link is absent rather than overlooked."""
    lines = _evidence_copy_lines([{**EVIDENCE[0], "url": None}], 5, "- none")

    assert "(no URL stored)" in lines[0]
    assert not lines[0].endswith(" ")


def test_no_evidence_falls_back_to_the_given_sentence():
    assert _evidence_copy_lines([], 5, "- No matched source items.") == [
        "- No matched source items."
    ]


def test_the_limit_is_respected():
    many = [{**EVIDENCE[0], "claim": f"Item {i}"} for i in range(10)]

    assert len(_evidence_copy_lines(many, 3, "- none")) == 3


@pytest.mark.parametrize("builder,args", [
    (
        _client_brief_copy_text,
        ("Headline", "Summary text.", EVIDENCE, ["Check the originals."]),
    ),
    (
        _entity_brief_copy_text,
        ("Hristijan Mickoski", "Summary text.", EVIDENCE, [], ["Check the originals."]),
    ),
])
def test_every_copied_brief_carries_its_links(builder, args):
    """The two paths a client forwards to someone outside the product."""
    text = builder(*args)

    assert "https://telma.test/tender" in text
    assert "https://sitel.test/deadline" in text
    assert "[S1]" in text and "[S2]" in text


def test_the_labels_run_in_order_so_a_quote_can_be_traced():
    text = _client_brief_copy_text("H", "S", EVIDENCE, [])
    labels = re.findall(r"\[S(\d+)\]", text)

    assert labels == ["1", "2"]


# -- Guard --------------------------------------------------------------

import ast
import pathlib

API_SOURCE = pathlib.Path(__file__).resolve().parents[1] / "src" / "api" / "main.py"


def _copy_text_builders():
    """Every helper that assembles text for a client to paste."""
    tree = ast.parse(API_SOURCE.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name.endswith("_copy_text"):
            yield node


def test_the_guard_still_finds_the_copy_builders():
    names = [node.name for node in _copy_text_builders()]

    assert len(names) >= 2, f"only found {names}; this guard has gone blind"


def test_every_copy_builder_that_lists_evidence_goes_through_the_shared_helper():
    """A new copy path that formats evidence inline is how the links
    got dropped the first time. One helper, so attribution cannot be
    forgotten in a f-string."""
    offenders = []
    for node in _copy_text_builders():
        body = ast.dump(node)
        takes_evidence = any(
            arg.arg == "evidence_brief" for arg in node.args.args
        )
        if takes_evidence and "_evidence_copy_lines" not in body:
            offenders.append(node.name)

    assert not offenders, (
        "These build evidence lines themselves instead of calling "
        f"_evidence_copy_lines, so their links can go missing: {offenders}"
    )


@pytest.mark.parametrize("stored,shown", [
    ("2026-10-29T15:07:05.275986", "2026-10-29"),
    ("2026-10-29", "2026-10-29"),
    (None, "no date"),
])
def test_the_date_is_a_date_not_a_timestamp(stored, shown):
    """This text goes into an email; microseconds are noise there."""
    line = _evidence_copy_lines([{**EVIDENCE[0], "published_at": stored}], 1, "- none")[0]

    assert f"(Telma, {shown})" in line
