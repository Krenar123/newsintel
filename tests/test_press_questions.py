"""A party is not asked to describe its position; it is asked where the
position does not hold.

The briefing carried the same three Q&A prompts every time -- what is
your strongest evidence, is this legally confirmed, what still needs
verification. The product already knew where the real questions were:
it was listing them as warnings on one screen while promising a Q&A on
another.
"""

import datetime

import pytest

from src.intelligence.press_questions import build_press_questions


def claim(text, status, legal=False, evidence=None):
    return {
        "claim": text,
        "status": status,
        "legal_review_required": legal,
        "evidence": evidence or [],
    }


def cited(source_name, title="Reported development"):
    return [{"source_name": source_name, "claim": title, "url": f"https://{source_name.lower()}.test/a"}]


def build(**overrides):
    base = {
        "topic": "the road tender",
        "claim_support_matrix": [],
        "single_source_claims": [],
        "legal_context": [],
        "attack_categories": {},
        "opponents": [],
        "grounding_contract": {"decision": "caution"},
    }
    base.update(overrides)
    return build_press_questions(**base)


def questions(result):
    return [row["question"] for row in result["questions"]]


def find(result, fragment):
    found = [row for row in result["questions"] if fragment in row["question"]]
    assert found, f"{fragment!r} not in {questions(result)}"
    return found[0]


def test_an_unsupported_claim_becomes_the_first_question():
    result = build(claim_support_matrix=[
        claim("the ministry hid the contract", "unsupported_by_current_data"),
    ])
    row = find(result, "What is your evidence")

    assert row["risk"] == "high"
    assert "Nothing in the stored coverage supports this" in row["why_they_will_ask"]
    assert "Do not assert it" in row["how_to_answer"]


def test_legal_wording_is_asked_about_as_an_accusation():
    result = build(
        claim_support_matrix=[claim("officials took bribes", "legal_review_required", legal=True)],
        legal_context=[{"area": "defamation"}],
    )
    row = find(result, "accusing someone of a crime")

    assert row["risk"] == "high"
    assert "defamation" in row["why_they_will_ask"]
    assert "until counsel has cleared the wording" in row["how_to_answer"]


def test_a_single_source_claim_invites_the_confirmation_question():
    result = build(claim_support_matrix=[
        claim("the deadline was moved", "single_source", evidence=cited("Telma")),
    ])
    row = find(result, "Only Telma has reported")

    assert row["risk"] == "medium"
    assert "the deadline was moved" in row["question"]
    assert "Attribute it to Telma" in row["how_to_answer"]
    assert row["evidence"][0]["source_name"] == "Telma"


def test_attack_coverage_about_the_party_is_its_own_question():
    """Raising a topic invites the comparison with what is being written
    about you."""
    result = build(attack_categories={"corruption": 4})
    row = find(result, "your own party")

    assert row["risk"] == "high"
    assert "4 item(s)" in row["why_they_will_ask"]
    assert "Changing the subject on camera" in row["how_to_answer"]


def test_a_quiet_attack_theme_is_only_medium_risk():
    result = build(attack_categories={"competence": 1})

    assert find(result, "your own party")["risk"] == "medium"


def test_an_opponent_on_the_record_gets_a_response_question():
    result = build(opponents=[{
        "name": "Venko Filipce", "claim": "The tender followed every rule",
        "source_name": "Sitel", "url": "https://sitel.test/x",
    }])
    row = find(result, "Venko Filipce says the opposite")

    assert "The tender followed every rule" in row["why_they_will_ask"]
    assert "Do not characterise their motive" in row["how_to_answer"]


def test_timing_is_always_asked():
    result = build()

    assert find(result, "Why are you raising the road tender now?")["risk"] == "low"


def test_a_held_briefing_is_asked_whether_it_can_stand_behind_itself():
    result = build(grounding_contract={"decision": "hold"})
    row = find(result, "stand behind every claim")

    assert row["risk"] == "high"
    assert "Do not hold the conference on this material yet" in row["how_to_answer"]


def test_a_cleared_briefing_is_not_asked_that():
    result = build(grounding_contract={"decision": "ready"})

    assert not [q for q in questions(result) if "stand behind" in q]


def test_the_hardest_question_leads():
    result = build(
        claim_support_matrix=[claim("the ministry hid the contract", "unsupported_by_current_data")],
        opponents=[{"name": "Venko Filipce", "claim": "It followed the rules"}],
    )

    assert result["questions"][0]["risk"] == "high"
    assert result["headline"].startswith("The hardest question is likely: What is your evidence")
    assert result["high_risk"] == 1


def test_only_soft_questions_says_so():
    result = build(claim_support_matrix=[
        claim("the deadline was moved", "single_source", evidence=cited("Telma")),
    ])

    assert "No high-risk questions" in result["headline"]
    assert result["high_risk"] == 0


def test_two_claims_on_one_outlet_are_two_questions():
    """They were collapsed into one, which produced "Only Telma has
    reported that" with nothing for "that" to point at. A speaker cannot
    rehearse an answer to a question with no subject."""
    result = build(
        claim_support_matrix=[
            claim("the deadline was moved", "single_source", evidence=cited("Telma")),
            claim("the contract was hidden", "single_source", evidence=cited("Telma")),
        ],
    )
    telma = [q for q in questions(result) if "Only Telma" in q]

    assert len(telma) == 2
    assert all('"' in q for q in telma), telma


def test_an_identical_question_is_still_asked_once():
    result = build(
        claim_support_matrix=[
            claim("the deadline was moved", "single_source", evidence=cited("Telma")),
            claim("the deadline was moved", "single_source", evidence=cited("Telma")),
        ],
    )

    assert len([q for q in questions(result) if "Only Telma" in q]) == 1


def test_a_single_source_item_repeating_a_claim_is_skipped():
    """Same claim from the matrix and the evidence bucket is one gap."""
    result = build(
        claim_support_matrix=[claim("the deadline was moved", "single_source",
                                    evidence=cited("Telma"))],
        single_source_claims=[{"source_name": "Telma", "claim": "the deadline was moved",
                               "url": "https://telma.test/b"}],
    )

    assert len([q for q in questions(result) if "the deadline was moved" in q]) == 1


def test_a_single_source_item_from_a_new_outlet_is_added():
    result = build(
        claim_support_matrix=[claim("a", "single_source", evidence=cited("Telma"))],
        single_source_claims=[{"source_name": "Sitel", "claim": "only Sitel has this",
                               "url": "https://sitel.test/b"}],
    )

    assert [q for q in questions(result) if "Sitel" in q]


def test_a_supported_claim_produces_no_question():
    """The briefing's strong material is not a weakness to rehearse."""
    result = build(claim_support_matrix=[claim("documented fact", "source_supported")])

    assert not [q for q in questions(result) if "documented fact" in q]


def test_a_long_claim_is_shortened_in_the_question():
    long_claim = " ".join(["word"] * 30)
    result = build(claim_support_matrix=[claim(long_claim, "unsupported_by_current_data")])

    assert "..." in find(result, "What is your evidence")["question"]


def test_the_list_is_bounded():
    result = build(claim_support_matrix=[
        claim(f"claim {index}", "unsupported_by_current_data") for index in range(30)
    ])

    assert len(result["questions"]) <= 10


def test_the_note_admits_what_it_cannot_see():
    note = build()["note"]

    assert "not a prediction" in note
    assert "outside the stored coverage" in note


class TestThroughTheBriefing:
    """The questions have to come from the briefing's real gaps, which
    only the endpoint assembles."""

    @pytest.fixture(scope="class")
    def api(self, tmp_path_factory):
        from fastapi.testclient import TestClient
        from config import settings
        from src.api import main

        url = f"sqlite:///{tmp_path_factory.mktemp('db') / 'press_api.db'}"
        original = settings.database_url
        settings.database_url = url
        with TestClient(main.app) as client:
            yield client
        settings.database_url = original

    @pytest.fixture(scope="class")
    def party(self, api):
        import datetime as dt

        from src.clock import utc_now
        from src.api import main
        from src.models.database import (
            Article, Client, ClientType, Source, SubscriptionPlan, User, UserRole,
        )

        session = main.SessionFactory()
        try:
            source = Source(name="Telma", url="https://telma.test", country_code="mk",
                            language="mk", source_type="news", reliability_score=0.8)
            session.add(source)
            session.flush()
            when = utc_now() - dt.timedelta(days=2)
            session.add(Article(
                source_id=source.id, url="https://telma.test/tender",
                title="Questions raised over the road tender",
                content=("Venko Filipce said the road tender followed every rule. "
                         "Opposition figures allege corruption in the tender process."),
                search_text="road tender corruption filipce",
                published_at=when, fetched_at=when, ingested_at=when,
                content_hash="press-1", language="mk", ingestion_method="rss",
            ))
            # The war room is a campaign-plan feature; a pro party is
            # refused before any of this runs.
            record = Client(name="Party account", email="party@example.com",
                            client_type=ClientType.POLITICAL_PARTY,
                            plan=SubscriptionPlan.CAMPAIGN, country_code="mk",
                            identity_verified_at=datetime.datetime(2026, 11, 1))
            session.add(record)
            session.flush()
            session.add(User(email="party.user@example.com", name="party",
                             password_hash=main._hash_password("Str0ng-Passw0rd!"),
                             role=UserRole.CLIENT, client_id=record.id))
            session.commit()
            return record.id
        finally:
            session.close()

    def _brief(self, api, party, **body):
        login = api.post("/api/v1/auth/login", json={
            "email": "party.user@example.com", "password": "Str0ng-Passw0rd!",
        })
        assert login.status_code == 200, login.text
        payload = {"topic": "the road tender", "days": 30}
        payload.update(body)
        return api.post(
            f"/api/v1/clients/{party}/party-briefing",
            json=payload,
            headers={"Authorization": f"Bearer {login.json()['access_token']}"},
        )

    def test_the_briefing_carries_prepared_questions(self, api, party):
        response = self._brief(api, party)

        assert response.status_code == 200, response.text
        questions = response.json()["press_questions"]
        assert questions["questions"], questions
        assert questions["headline"]
        assert "not a prediction" in questions["note"]

    def test_timing_is_asked_about_the_actual_topic(self, api, party):
        body = self._brief(api, party).json()["press_questions"]

        assert any("Why are you raising the road tender now?" == row["question"]
                   for row in body["questions"]), body["questions"]

    def test_a_named_opponent_in_the_coverage_becomes_a_question(self, api, party):
        """The opponent has to be found in the stored articles, not just
        echoed back from the request."""
        body = self._brief(api, party, include_opponents=["Venko Filipce"]).json()
        questions = body["press_questions"]["questions"]
        opponent = [row for row in questions if "Venko Filipce says the opposite" in row["question"]]

        assert opponent, [row["question"] for row in questions]
        assert opponent[0]["evidence"][0]["source_name"] == "Telma"

    def test_an_opponent_who_is_not_in_the_coverage_gets_no_response_question(self, api, party):
        """There is nothing for them to have said, so there is nothing to
        rehearse a response to. The name still shows up as an unsupported
        claim, which is correct: the party named an opponent the stored
        coverage does not mention."""
        body = self._brief(api, party, include_opponents=["Nobody Here"]).json()
        questions = body["press_questions"]["questions"]

        assert not [row for row in questions if "says the opposite" in row["question"]]

    def test_a_labelled_claim_is_not_quoted_back_with_its_label(self, api, party):
        """The briefing labels the claims it builds from form fields.
        Printing "Opponent/claim to address: X" back at the party reads as
        though the product is quoting them to themselves -- and the same
        label was already leaking into the do-not-say and verification
        lists before this."""
        body = self._brief(api, party, include_opponents=["Nobody Here"]).json()
        everything = " ".join([
            *(row["question"] for row in body["press_questions"]["questions"]),
            *body["do_not_say_unless_verified"],
            *body["claims_to_verify"],
        ])

        assert "Opponent/claim to address:" not in everything
        assert "Entity to mention:" not in everything


@pytest.mark.parametrize("status", [
    "unsupported_by_current_data", "single_source", "legal_review_required",
])
def test_a_claim_built_from_a_form_field_is_not_questioned_as_a_claim(status):
    """The briefing turns "opponents to address" into claims so the
    matcher can look for them. Questioning them produced things like
    'Only Telma has reported "Venko Filipce"' -- a name, asked about as
    though the party had asserted it. Opponents get their own question;
    names to mention get none."""
    result = build(claim_support_matrix=[{
        "claim": "Opponent/claim to address: Venko Filipce",
        "display_claim": "Venko Filipce",
        "status": status,
        "legal_review_required": status == "legal_review_required",
        "evidence": cited("Telma"),
    }])

    assert not [q for q in questions(result) if "Venko Filipce" in q], questions(result)


def test_a_real_claim_with_no_label_is_still_questioned():
    """The skip must key on the label, not on having a display_claim."""
    result = build(claim_support_matrix=[{
        "claim": "the ministry hid the contract",
        "display_claim": "the ministry hid the contract",
        "status": "unsupported_by_current_data",
        "legal_review_required": False,
        "evidence": [],
    }])

    assert [q for q in questions(result) if "the ministry hid the contract" in q]
