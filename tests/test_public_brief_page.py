# -*- coding: utf-8 -*-
"""The free weekly brief, and the only door here that is not a login.

Section 5: "a weekly what-happened-with-sources that a reader can
forward is the cheapest way this product gets its next client, and a
newsletter behind a login is not forwarded." The endpoint has been
deliberately unauthenticated since it was written and
`POST /briefs/weekly/subscribe` has sat beside it with no caller, so
the one free thing had no page -- a reader could only be pointed at
`/api/v1/briefs/weekly` and shown JSON.

Confirming and unsubscribing already answer with real pages, in the
subscriber's own language, with RFC 8058 one-click handled. This is
the missing third.
"""

import pathlib
import re

import pytest

FRONTEND = pathlib.Path(__file__).resolve().parents[1] / "frontend/src"


def _rendered(path: str) -> str:
    body = (FRONTEND / path).read_text(encoding="utf-8")
    body = re.sub(r"/\*.*?\*/", " ", body, flags=re.DOTALL)
    return re.sub(r"^\s*//.*$", " ", body, flags=re.MULTILINE)


def _i18n(language: str) -> str:
    body = (FRONTEND / "i18n.ts").read_text(encoding="utf-8")
    start = body.index(f"const {language}: Dictionary = {{")
    return body[start:body.index("\n};", start)]


@pytest.fixture(scope="module")
def api(tmp_path_factory):
    from fastapi.testclient import TestClient
    from config import settings
    from src.api import main

    url = f"sqlite:///{tmp_path_factory.mktemp('db') / 'public.db'}"
    original = settings.database_url
    settings.database_url = url
    with TestClient(main.app, raise_server_exceptions=False) as client:
        yield client
    settings.database_url = original


class TestItIsReadableWithoutAnAccount:
    def test_the_brief_needs_no_token(self, api):
        """404 until one is published, never 401. A newsletter that
        asks who you are is not forwarded."""
        assert api.get("/api/v1/briefs/weekly").status_code in (200, 404)

    def test_subscribing_needs_no_token(self, api):
        response = api.post(
            "/api/v1/briefs/weekly/subscribe",
            json={"email": "reader@example.com", "consent": True},
        )
        assert response.status_code not in (401, 403)


class TestConsentIsAsked(object):
    def test_a_request_without_consent_is_refused(self, api):
        """No default on the field, on purpose: "a pre-ticked box is
        not consent under the ЗЗЛП any more than it is under the
        GDPR"."""
        response = api.post(
            "/api/v1/briefs/weekly/subscribe",
            json={"email": "reader@example.com"},
        )
        assert response.status_code == 422

    def test_consent_set_to_false_is_refused(self, api):
        response = api.post(
            "/api/v1/briefs/weekly/subscribe",
            json={"email": "reader@example.com", "consent": False},
        )
        assert response.status_code == 422

    def test_the_page_asks_rather_than_announces(self):
        """A sentence saying what will happen is a notice. The thing
        that sends `consent` has to be a box somebody ticks, and it
        has to start unticked. The first version of this page sent no
        consent at all and the schema caught it with a 422."""
        page = _rendered("weeklyBrief.tsx")
        assert 'type="checkbox"' in page
        # Unticked to begin with: a pre-ticked box is not consent.
        # Anchored to the consent state -- `useState(false)` alone
        # matched the `sending` flag, so ticking the box by default
        # passed.
        assert "const [consent, setConsent] = useState(false)" in page
        assert "checked={consent}" in page
        assert "consent: true" in page

    def test_the_submit_waits_for_the_tick(self):
        page = _rendered("weeklyBrief.tsx")
        assert "disabled={sending || !consent" in page

    def test_the_client_cannot_default_it(self):
        """Typed `true`, not `boolean`: a caller that forgets it
        fails to compile rather than at runtime."""
        client = _rendered("api.ts")
        block = client[client.index("subscribeToWeeklyBrief:"):]
        block = block[:block.index("}) =>")]
        assert "consent: true;" in block


class TestWhatTheReaderIsTold:
    @pytest.mark.parametrize("status,key", [
        (429, "brief.throttled"),
        (503, "brief.emailOff"),
    ])
    def test_each_refusal_has_its_own_sentence(self, status, key):
        """503 is the state a fresh deployment is in -- SMTP_ENABLED
        is false until a test send -- so "could not sign you up" is
        the wrong thing to say to the first reader the product ever
        has."""
        page = _rendered("weeklyBrief.tsx")
        assert str(status) in page
        assert f't("{key}")' in page

    def test_a_failed_load_is_not_shown_as_no_brief(self):
        """404 means none published yet. Anything else means we could
        not look, and saying "there is no brief" would have the reader
        conclude the thing does not exist."""
        page = _rendered("weeklyBrief.tsx")
        assert "error.status === 404" in page
        assert 't("brief.failed")' in page
        assert 't("brief.none")' in page

    def test_the_same_answer_is_given_whatever_happened(self, api):
        """The server answers identically for a new address, a known
        one and a nonsense one, because a public form that
        distinguished them would answer "is this journalist on the
        list?"."""
        main_source = (
            pathlib.Path(__file__).resolve().parents[1] / "src/api/main.py"
        ).read_text(encoding="utf-8")
        block = main_source[main_source.index("def subscribe_to_weekly_brief"):]
        block = block[:block.index("@app.get(\"/api/v1/briefs/weekly/confirm\")")]
        assert block.count("same_answer") >= 3

    def test_a_story_links_to_the_outlet_not_to_us(self):
        """The brief is forwarded on the strength of being checkable."""
        page = _rendered("weeklyBrief.tsx")
        # The condition, not the name: `story.lead_url` also appears
        # in the href just below, so replacing the test with `false`
        # left the string in the file and the link unrendered.
        assert "story.lead_url ? (" in page
        assert 'href={story.lead_url}' in page
        assert 'target="_blank"' in page


class TestThePageIsReachable:
    def test_the_path_is_public_and_checked_first(self):
        app = _rendered("App.tsx")
        assert '=== "/brief"' in app
        # Before the invitation branch, before the second factor, and
        # before the login screen: a reader has none of those.
        assert app.index("if (publicBrief)") < app.index("if (!currentUser && invitationToken)")

    def test_it_is_wrapped_in_a_language_provider(self):
        """`useLanguage` throws outside one, and the pre-auth screens
        are outside the provider the product uses. A Macedonian
        newsletter rendered in English is not forwarded here."""
        app = _rendered("App.tsx")
        block = app[app.index("if (publicBrief)"):]
        block = block[:block.index("if (!currentUser && invitationToken)")]
        assert "<LanguageProvider" in block
        assert "<WeeklyBriefPage" in block

    def test_there_is_a_way_back_to_signing_in(self):
        app = _rendered("App.tsx")
        assert "setPublicBrief(false)" in app

    @pytest.mark.parametrize("language", ["en", "mk", "sq"])
    def test_the_page_speaks_every_language(self, language):
        block = _i18n(language)
        for key in ("brief.standfirst", "brief.subscribe", "brief.consent",
                    "brief.pending", "brief.emailOff", "brief.none"):
            assert f'"{key}"' in block, f"{key} missing from {language}"
        if language != "en":
            assert "Send it to me" not in block


class TestTheBriefItselfReadsAsEnglish:
    """Calls `_opening`, rather than searching its source.

    The first version of this grepped `weekly_brief.py` for pieces of
    the sentence, which is a test of the file's spelling and not of
    what a reader is shown. It also could not tell the two branches
    apart.
    """

    @staticmethod
    def _opening(article_count: int) -> str:
        from src.intelligence.weekly_brief import WeekWindow, _opening
        import datetime as dt

        # `label` is a property, not a field: the window is the two
        # dates and the phrase is derived from them.
        window = WeekWindow(
            start=dt.datetime(2026, 11, 30),
            end=dt.datetime(2026, 12, 7),
        )
        return _opening([], article_count, window)

    @pytest.mark.parametrize("count,expected", [
        (1, "1 article was collected"),
        (4, "4 articles were collected"),
    ])
    def test_the_empty_week_sentence_agrees_with_itself(self, count, expected):
        """It said "4 article(s) were collected" -- a developer's
        plural in the first sentence a reader of the free brief sees
        on a week the clustering has not run. Fixing the noun alone
        would have left "1 article were"."""
        assert self._opening(count).startswith(expected)

    def test_it_still_separates_the_two_silences(self):
        """No articles at all is a collection gap and says so;
        articles with no clusters is the grouping not having run.
        Blaming the scrapers for the clusterer sends somebody to fix
        the wrong thing."""
        assert "grouping has not run" in self._opening(4)
        assert "gap in what we" in self._opening(0)
