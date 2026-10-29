"""A response draft must never carry another version's Macedonian wording."""

from pathlib import Path

import pytest

from src.intelligence.grounded_ai import output_language_instruction
from src.intelligence.drafting import (
    _mk_response_template,
    _sq_response_template,
    response_draft_version,
)
from src.i18n import draft_primary_label, draft_translations


# Drafts built from a fixed Macedonian template in _mk_response_template.
TEMPLATED_VERSIONS = [
    "holding_statement",
    "firm_rebuttal",
    "request_correction",
    "press_qa_answer",
    "legal_review_hold",
]

# Inserted by _build_response_pack from grounded AI output, so its English text
# is generated and no reviewed Macedonian version exists for it.
GENERATED_VERSION = "ai_evidence_bound_response"


def _draft(version_id: str, language: str = "en") -> dict:
    return response_draft_version(
        language=language,
        version_id=version_id,
        tone="test tone",
        use_case="test use case",
        status="internal_review",
        public_readiness="caution",
        target="Test Target",
        text="English draft body.",
    )


@pytest.mark.parametrize("version_id", TEMPLATED_VERSIONS)
def test_templated_drafts_keep_their_macedonian_version(version_id):
    draft = _draft(version_id)
    assert draft["mk_text"], f"{version_id} lost its Macedonian template"


def test_generated_draft_has_no_macedonian_text():
    """Substituting a template here would publish text the client never read."""
    assert _mk_response_template(GENERATED_VERSION, "Test Target") is None
    assert _draft(GENERATED_VERSION)["mk_text"] is None


def test_unknown_version_does_not_inherit_the_holding_statement():
    holding = _mk_response_template("holding_statement", "Test Target")
    assert holding
    assert _mk_response_template("some_future_draft", "Test Target") is None


def test_macedonian_versions_are_distinct_per_draft():
    texts = [_mk_response_template(version, "Test Target") for version in TEMPLATED_VERSIONS]
    assert len(set(texts)) == len(texts), "two drafts share one Macedonian text"


def test_frontend_declares_the_ai_fields_the_backend_returns():
    """_build_response_pack writes these, so the UI types must know about them."""
    api_types = Path(__file__).resolve().parents[1] / "frontend" / "src" / "api.ts"
    source = api_types.read_text(encoding="utf-8")
    for field in ("ai_explanation", "ai_recommended_actions"):
        assert field in source, (
            f"the backend sets {field} but frontend/src/api.ts does not declare it, "
            "so the generated text would be dropped before it reaches the client"
        )


@pytest.mark.parametrize("version_id", TEMPLATED_VERSIONS)
def test_templated_drafts_have_an_albanian_version(version_id):
    """North Macedonia's Albanian-language clients publish in Albanian."""
    assert _draft(version_id)["sq_text"], f"{version_id} has no Albanian template"


def test_generated_draft_has_no_albanian_text():
    assert _sq_response_template(GENERATED_VERSION, "Test Target") is None
    assert _draft(GENERATED_VERSION)["sq_text"] is None


def test_albanian_versions_are_distinct_per_draft():
    texts = [_sq_response_template(version, "Test Target") for version in TEMPLATED_VERSIONS]
    assert len(set(texts)) == len(texts), "two drafts share one Albanian text"


@pytest.mark.parametrize("version_id", TEMPLATED_VERSIONS)
def test_macedonian_and_albanian_texts_differ(version_id):
    draft = _draft(version_id)
    assert draft["mk_text"] != draft["sq_text"]


def test_a_draft_defaults_to_english():
    assert _draft("holding_statement")["language"] == "en"


def test_a_generated_draft_records_the_language_it_was_written_in():
    """The AI draft is generated in the client's language, not English."""
    draft = _draft(GENERATED_VERSION, language="sq")
    assert draft["language"] == "sq"
    assert draft_primary_label(draft) == "Albanian draft"


def test_exports_label_the_primary_draft_by_its_own_language():
    english = _draft("holding_statement")
    assert draft_primary_label(english) == "English draft"
    labels = [label for label, _ in draft_translations(english)]
    assert labels == ["Macedonian working draft", "Albanian working draft"]


def test_exports_do_not_repeat_the_primary_language_as_a_translation():
    albanian = _draft("holding_statement", language="sq")
    labels = [label for label, _ in draft_translations(albanian)]
    assert labels == ["Macedonian working draft"]


@pytest.mark.parametrize(
    "code,name",
    [("en", "English"), ("mk", "Macedonian"), ("sq", "Albanian"), ("", "English")],
)
def test_generation_asks_for_the_clients_language(code, name):
    assert f"in {name}" in output_language_instruction(code)


def test_generation_keeps_quotes_in_the_source_language():
    """Translating a quote would break the exact-substring grounding check."""
    assert "never translated" in output_language_instruction("sq")


def test_the_party_briefing_declares_its_generated_opening():
    """It is built from AI output, so the UI types must know it exists."""
    api_types = Path(__file__).resolve().parents[1] / "frontend" / "src" / "api.ts"
    assert "ai_evidence_bound_opening" in api_types.read_text(encoding="utf-8")


def test_the_party_briefing_is_generated_in_the_clients_language():
    """_build_party_briefing passes client.language to the generator."""
    source = (
        Path(__file__).resolve().parents[1] / "src" / "api" / "main.py"
    ).read_text(encoding="utf-8")
    opening = source.index('draft_outputs["ai_evidence_bound_opening"]')
    generation = source.rindex("grounded_work_product_generation(", 0, opening)
    call = source[generation:opening]
    assert "language=client.language" in call
