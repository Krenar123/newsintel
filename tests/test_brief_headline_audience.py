"""The first line of the brief, read by the person it was written for.

The summary under it and the actions under that were both made
audience-aware -- a reader is not going to publish a rebuttal, a
newsroom is not defending itself. The headline above them was not, so
it opened with the account's own name and graded the coverage as a
"watchlist signal" regardless of who was reading:

    Reporter Desk: Critical watchlist signal on Hristijan Mickoski
    Hristijan Mickoski: Critical watchlist signal on Hristijan Mickoski

The first puts a newsroom's masthead where the subject of the story
goes. The second says the name twice. Both are also the first line of
`copy_text`, which is what leaves the console on the clipboard.
"""

import pytest

from src.api.main import _client_brief_headline
from src.models.database import Client, ClientType


def client(name: str, client_type: ClientType) -> Client:
    return Client(name=name, email=f"{name}@test", client_type=client_type)


def risk(label: str, severity: str = "critical") -> dict:
    return {"label": label, "severity": severity, "recommended_action": "..."}


def test_a_newsroom_is_not_the_subject_of_the_coverage_it_tracks():
    headline = _client_brief_headline(
        client("Reporter Desk", ClientType.JOURNALIST),
        [risk("Hristijan Mickoski")],
        [],
    )

    assert "Reporter Desk" not in headline
    assert headline.startswith("Hristijan Mickoski")


def test_a_newsroom_is_not_told_it_has_a_watchlist_signal():
    """That phrase belongs to someone deciding whether to answer
    something said about them. A newsroom is deciding whether a story
    stands up."""
    headline = _client_brief_headline(
        client("Reporter Desk", ClientType.JOURNALIST),
        [risk("Hristijan Mickoski")],
        [],
    )

    assert "watchlist signal" not in headline
    assert "before writing" in headline


def test_a_due_diligence_desk_gets_its_own_question():
    headline = _client_brief_headline(
        client("Risk Desk", ClientType.BUSINESS_RISK),
        [risk("Some Holding AD")],
        [],
    )

    assert "bearing on the assessment" in headline
    assert "Risk Desk" not in headline


def test_a_subject_watching_themselves_is_named_once():
    headline = _client_brief_headline(
        client("Hristijan Mickoski", ClientType.POLITICAL_FIGURE),
        [risk("Hristijan Mickoski")],
        [],
    )

    assert headline.count("Hristijan Mickoski") == 1


def test_an_agency_still_names_the_account_it_is_reporting_on():
    """The one case where the prefix carries information: the agency is
    not the subject, and its console holds several accounts."""
    headline = _client_brief_headline(
        client("Vardar Communications", ClientType.PR_AGENCY),
        [risk("Hristijan Mickoski")],
        [],
    )

    assert headline.startswith("Vardar Communications:")
    assert "Hristijan Mickoski" in headline


@pytest.mark.parametrize(
    "client_type",
    [ClientType.JOURNALIST, ClientType.POLITICAL_FIGURE, ClientType.PR_AGENCY],
)
def test_one_match_is_not_called_matches(client_type):
    class _Article:
        pass

    headline = _client_brief_headline(client("Desk", client_type), [], [_Article()])

    assert "1 new watchlist match " in headline + " "
    assert "1 new watchlist matches" not in headline
