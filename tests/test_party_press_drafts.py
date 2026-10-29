"""The party press drafts exist in the client's language, and in the PDF.

Both halves were missing: the drafts were English only, and the party
briefing PDF rendered every other section but not these.
"""

import pytest

from src.intelligence.drafting import (
    _party_press_translations,
    party_draft_outputs,
)
from src.delivery.briefing_export import BriefingExportGenerator
from src.i18n import LANGUAGE_NAMES

EVIDENCE = [{"claim": "Telma reported a tender review", "source_name": "Telma"}]
LEGAL = [{"area": "Anti-corruption"}]
PUBLISHABLE = ("press_statement", "short_social_response")


@pytest.fixture
def drafts():
    return party_draft_outputs(
        topic="tenderot",
        objective=None,
        audience=None,
        tone=None,
        evidence_brief=EVIDENCE,
        claims_to_verify=["Verify the dates"],
        legal_context=LEGAL,
        briefing_strategy={},
    )


def test_both_languages_are_offered(drafts):
    assert set(drafts["translations"]) == {"mk", "sq"}


@pytest.mark.parametrize("language", ["mk", "sq"])
@pytest.mark.parametrize("key", PUBLISHABLE)
def test_each_publishable_draft_has_a_version(drafts, language, key):
    assert drafts["translations"][language][key].strip()


@pytest.mark.parametrize("key", PUBLISHABLE)
def test_the_languages_do_not_share_wording(drafts, key):
    """A client approves one text and publishes it, so a Macedonian draft
    must not be the Albanian one."""
    assert drafts["translations"]["mk"][key] != drafts["translations"]["sq"][key]
    assert drafts["translations"]["mk"][key] != drafts[key]


def test_the_macedonian_draft_is_in_cyrillic(drafts):
    text = drafts["translations"]["mk"]["press_statement"]

    assert any("Ѐ" <= character <= "ӿ" for character in text)


def test_guidance_is_not_offered_as_a_publishable_draft(drafts):
    """attack_rebuttal and qa_prep tell a spokesperson what to do; they are
    not statements, so they get no translations and no draft slot."""
    for language in ("mk", "sq"):
        assert set(drafts["translations"][language]) == set(PUBLISHABLE)


def test_the_sourced_claim_passes_through_untranslated(drafts):
    """Evidence stays in the language its source wrote it in."""
    for language in ("mk", "sq"):
        assert "Telma reported a tender review" in (
            drafts["translations"][language]["press_statement"]
        )


def test_the_legal_note_follows_the_language():
    with_area = _party_press_translations("t", "c", "S", "Anti-corruption")
    without = _party_press_translations("t", "c", "S", None)

    assert "Anti-corruption" in with_area["sq"]["short_social_response"]
    assert "Anti-corruption" not in without["sq"]["short_social_response"]
    assert with_area["mk"]["short_social_response"] != without["mk"]["short_social_response"]


@pytest.mark.parametrize("language", ["mk", "sq"])
def test_the_pdf_leads_with_the_clients_language_and_keeps_the_english(drafts, tmp_path, language):
    generator = BriefingExportGenerator(tmp_path)

    rendered = [
        element.getPlainText()
        for element in generator._party_drafts_section(drafts, language)
    ]
    joined = " | ".join(rendered)
    headings = [line for line in rendered if line.startswith("Press statement (")]

    assert headings[0] == f"Press statement ({LANGUAGE_NAMES[language]})"
    assert "Press statement (English)" in joined
    assert drafts["translations"][language]["press_statement"] in joined


def test_the_pdf_keeps_spokesperson_notes_apart(drafts, tmp_path):
    generator = BriefingExportGenerator(tmp_path)

    rendered = " | ".join(
        element.getPlainText() for element in generator._party_drafts_section(drafts, "en")
    )

    assert "Spokesperson notes, not text to publish" in rendered
    assert drafts["attack_rebuttal"] in rendered


def test_an_english_client_sees_no_duplicate(drafts, tmp_path):
    generator = BriefingExportGenerator(tmp_path)

    rendered = [
        element.getPlainText()
        for element in generator._party_drafts_section(drafts, "en")
    ]

    assert rendered.count("Press statement (English)") == 1
    assert "Press statement (Macedonian)" not in rendered


def test_the_pdf_section_survives_empty_drafts(tmp_path):
    generator = BriefingExportGenerator(tmp_path)

    rendered = " ".join(
        element.getPlainText() for element in generator._party_drafts_section({}, "mk")
    )

    assert "No drafts were generated." in rendered
