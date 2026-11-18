"""Adding people to the registry must not rewrite the people already in it.

The registry is hand-curated. Its aliases carry spellings a generator cannot
know -- "Hristijan Mickovski" beside "Hristijan Mickoski" -- and the whole
value of the file is that somebody decided those by hand.

Dumping the parsed file back out happens to be lossless today, because the
file was generated that way and round-trips byte for byte. These tests exist
because that is a property of this moment, not of the format: the first
person to add a comment, reorder an entry or wrap a long alias by hand would
have that work silently reformatted by the next run of the script.
"""

import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from propose_mp_registry import _append_entries  # noqa: E402

REGISTRY = ROOT / "config" / "entities" / "north_macedonia.yaml"


@pytest.fixture
def registry(tmp_path) -> Path:
    path = tmp_path / "registry.yaml"
    path.write_text(
        "country_code: mk\n"
        "entities:\n"
        "# a comment somebody wrote by hand\n"
        "- name: Христијан Мицкоски\n"
        "  type: person\n"
        "  aliases:\n"
        "  - Мицкоски\n"
        "  - Hristijan Mickovski\n",
        encoding="utf-8",
    )
    return path


def test_existing_bytes_are_left_exactly_as_they_were(registry):
    before = registry.read_text(encoding="utf-8")
    _append_entries(
        registry,
        [{"name": "Миле Лефков", "type": "person", "aliases": ["Лефков"]}],
        expected_before=1,
    )
    after = registry.read_text(encoding="utf-8")
    assert after.startswith(before), (
        "the curated part of the file was rewritten rather than appended to"
    )


def test_a_hand_written_comment_survives(registry):
    _append_entries(
        registry,
        [{"name": "Миле Лефков", "type": "person", "aliases": ["Лефков"]}],
        expected_before=1,
    )
    assert "# a comment somebody wrote by hand" in registry.read_text(encoding="utf-8")


def test_the_result_still_parses_into_the_right_shape(registry):
    _append_entries(
        registry,
        [{"name": "Миле Лефков", "type": "person", "aliases": ["Лефков"]}],
        expected_before=1,
    )
    data = yaml.safe_load(registry.read_text(encoding="utf-8"))
    assert data["country_code"] == "mk"
    assert [entry["name"] for entry in data["entities"]] == [
        "Христијан Мицкоски", "Миле Лефков"
    ]


def test_a_count_that_does_not_add_up_restores_the_file(registry):
    """The concatenation is re-read rather than trusted.

    A block appended at the wrong indentation still parses -- just into the
    wrong shape, and a registry that silently lost its curated half would be
    discovered much later.
    """
    before = registry.read_text(encoding="utf-8")
    with pytest.raises(SystemExit, match="restored"):
        _append_entries(
            registry,
            [{"name": "Миле Лефков", "type": "person", "aliases": ["Лефков"]}],
            expected_before=99,
        )
    assert registry.read_text(encoding="utf-8") == before


def test_a_file_with_no_trailing_newline_does_not_glue_entries_together(tmp_path):
    path = tmp_path / "registry.yaml"
    path.write_text(
        "country_code: mk\nentities:\n- name: Еден\n  type: person", encoding="utf-8"
    )
    _append_entries(
        path, [{"name": "Двајца", "type": "person", "aliases": []}], expected_before=1
    )
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert [entry["name"] for entry in data["entities"]] == ["Еден", "Двајца"]


def test_the_real_registry_holds_the_sitting_members():
    """A spot check on what actually shipped, not on a fixture."""
    data = yaml.safe_load(REGISTRY.read_text(encoding="utf-8"))
    names = {entry["name"] for entry in data["entities"]}
    assert "Тони Јаревски" in names, "the appended MPs are missing"
    assert "Христијан Мицкоски" in names, "a curated entry was lost"

    by_name = {entry["name"]: entry for entry in data["entities"]}
    assert by_name["Христијан Мицкоски"]["aliases"].count("Hristijan Mickovski") == 1, (
        "a hand-written spelling variant was rewritten"
    )

    # Nobody shares a bare surname with somebody else.
    emil = by_name.get("Емил Спасовски")
    assert emil is not None
    assert "Спасовски" not in emil["aliases"], (
        "a surname shared with Оливер Спасовски would file one man's "
        "coverage under the other's name"
    )
