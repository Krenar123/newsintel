# -*- coding: utf-8 -*-
"""The sign-in page asks for credentials and nothing else.

It used to be a two-column spread: seven "choose dashboard type"
cards -- Platform Control Room, Party War Room, Defense Desk, Client
Desk, Research Desk, Analyst Console, Daily Digest -- beside the
form, under the heading "Pick the workspace, then sign in with your
own account."

The cards could not do anything. What an account is was decided when
it was created, the server sends the right workspace back with the
token, and the page said so itself: "Selecting a dashboard type does
not grant access." A radio group that changes nothing, in front of
the one thing a returning client wants to do.

The question is a real one and it is asked in the right place now --
the second screen of onboarding, after the invitation is accepted,
where the answer sets what the account starts with
(`src/onboarding/invitations.py`). Removed from the login on 30
November 2026 at the owner's reading.

A source check, like the other frontend guards here: this suite has
no renderer. `frontend/tests/e2e/role-workspaces.spec.ts` asserts
the same thing against a running browser.
"""

import pathlib
import re

import pytest

from src.onboarding.invitations import SELECTABLE_TYPES

FRONTEND = pathlib.Path(__file__).resolve().parents[1] / "frontend/src"

#: The seven titles that used to be on the login page.
WORKSPACE_TITLES = (
    "Platform Control Room", "Party War Room", "Defense Desk",
    "Client Desk", "Research Desk", "Analyst Console", "Daily Digest",
)


def login_screen() -> str:
    """The LoginScreen component, with its comments stripped.

    Stripped because a comment is not something a person signing in
    can read. The guard below looks for the word "invitation" in the
    page's copy, and it passed with that sentence deleted -- the
    comment above the form mentions
    `src/onboarding/invitations.py`, and the regex was happy. Every
    assertion in this file is about what is rendered.
    """
    app = (FRONTEND / "App.tsx").read_text(encoding="utf-8")
    start = app.index("function LoginScreen(")
    end = app.index("\nconst pressPrepTemplates", start)
    body = app[start:end]
    body = re.sub(r"/\*.*?\*/", " ", body, flags=re.DOTALL)
    body = re.sub(r"^\s*//.*$", " ", body, flags=re.MULTILINE)
    return body


@pytest.mark.parametrize("title", WORKSPACE_TITLES)
def test_the_login_does_not_offer_a_workspace_to_pick(title):
    assert title not in login_screen(), (
        f"{title!r} is back on the sign-in page, where choosing it does nothing"
    )


def test_the_dashboard_profiles_list_is_gone_entirely():
    """Not merely unrendered. A list left behind is a list somebody
    wires back up."""
    app = (FRONTEND / "App.tsx").read_text(encoding="utf-8")

    assert "dashboardProfiles" not in app


def test_the_login_still_asks_for_what_it_needs():
    screen = login_screen()

    assert "Email" in screen
    assert "Password" in screen
    # And the second factor, when the server has asked for one.
    assert "Authenticator code" in screen
    assert "codeWanted" in screen


def test_the_login_says_how_to_get_an_account():
    """Taking the cards away must not leave somebody with no idea
    what to do. Accounts are opened by invitation, so the page says
    so rather than offering a sign-up that does not exist."""
    screen = login_screen()

    assert re.search(r"invitation", screen, re.I), (
        "nothing on the page explains how an account is obtained"
    )


def test_the_question_is_asked_where_the_answer_does_something():
    """Onboarding, not login: there it sets the entitlements."""
    onboarding = (FRONTEND / "onboarding.tsx").read_text(encoding="utf-8")

    assert "What kind of account is this?" in onboarding
    # Every type a person may choose has a label on that screen.
    for client_type in SELECTABLE_TYPES:
        assert client_type.value in onboarding, client_type.value
