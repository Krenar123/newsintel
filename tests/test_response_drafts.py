"""A response draft must never carry another version's Macedonian wording."""

from pathlib import Path

import pytest

from src.api.main import _mk_response_template, _response_draft_version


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


def _draft(version_id: str) -> dict:
    return _response_draft_version(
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
