# -*- coding: utf-8 -*-
"""Publishing the free weekly brief, from a screen.

The public page shipped on 2 December (§R) and nothing could put a
brief on it: composing, counting the list and sending were three
tested routes with no caller, so the only way to publish was a
`curl`. Giving the brief a reader created the same gap §I is about.

The send is the one route in this product that puts something in a
stranger's inbox. The server defaults `dry_run` to true for that
reason, and this screen is built so that the real send cannot be
reached without first seeing how many messages it is.
"""

import pathlib
import re

import pytest

FRONTEND = pathlib.Path(__file__).resolve().parents[1] / "frontend/src"
ROOT = pathlib.Path(__file__).resolve().parents[1]


def _rendered(path: str) -> str:
    body = (FRONTEND / path).read_text(encoding="utf-8")
    body = re.sub(r"/\*.*?\*/", " ", body, flags=re.DOTALL)
    return re.sub(r"^\s*//.*$", " ", body, flags=re.MULTILINE)


class TestTheRoutesHaveCallers:
    @pytest.mark.parametrize("route", [
        "/api/v1/admin/briefs/weekly/subscribers",
        "/api/v1/admin/briefs/weekly?country_code=",
        "/api/v1/admin/briefs/weekly/send",
    ])
    def test_it_is_called(self, route):
        assert route in _rendered("api.ts")

    def test_the_panel_is_mounted(self):
        app = _rendered("App.tsx")
        assert 'from "./adminNewsletter"' in app
        assert re.search(r"<AdminNewsletter[\s/>]", app)


class TestTheRealSendTakesADeliberateAct:
    def test_the_client_cannot_default_the_dry_run(self):
        """Typed as a required positional. A client that could omit
        it would be the thing that quietly sends."""
        client = _rendered("api.ts")
        assert "sendWeeklyBrief: (dryRun: boolean" in client

    def test_the_send_button_is_not_rendered_until_a_dry_run(self):
        panel = _rendered("adminNewsletter.tsx")
        assert "{armed ? (" in panel
        assert "useState(false)" in panel

    def test_only_a_dry_run_with_recipients_arms_it(self):
        """An operator who has not seen the number is guessing at how
        many strangers they are about to mail."""
        panel = _rendered("adminNewsletter.tsx")
        assert "setArmed((result.would_send ?? 0) > 0)" in panel

    @pytest.mark.parametrize("handler", ["compose", "dryRun", "send"])
    def test_every_handler_that_changes_the_number_disarms_it(self, handler):
        """Each one by name, not a count of the whole file.

        `count("setArmed(false)") >= 3` passed with one of the four
        deleted, which is the loose-guard mistake this file is
        otherwise about.
        """
        panel = _rendered("adminNewsletter.tsx")
        start = panel.index(f"const {handler} = useMutation(")
        block = panel[start:panel.index("});", start)]
        assert "setArmed(false)" in block or "setArmed((result" in block, (
            f"{handler} leaves a stale count armed"
        )

    def test_a_failed_dry_run_or_send_disarms_it(self):
        """Sliced from `onError:` to the end of that handler, not to
        the first `});` -- an `invalidateQueries({...});` inside the
        success handler closed the slice early."""
        panel = _rendered("adminNewsletter.tsx")
        for handler in ("dryRun", "send"):
            start = panel.index(f"const {handler} = useMutation(")
            error_at = panel.index("onError:", start)
            block = panel[error_at:panel.index("\n  });", error_at)]
            assert "setArmed(false)" in block, (
                f"a failure in {handler} leaves the send armed"
            )

    def test_the_button_says_how_many(self):
        panel = _rendered("adminNewsletter.tsx")
        assert "Send to ${preview?.would_send ?? 0}" in panel
        assert "cannot be undone" in panel


class TestNothingSilentlyDoesNothing:
    #: Every reason the server can refuse to send.
    REASONS = ("no_brief_published", "disabled", "no_from_address",
               "no_sender_identity", "no_recipients")

    @pytest.mark.parametrize("reason", REASONS)
    def test_each_reason_has_a_sentence(self, reason):
        """The server has always reported these and the first version
        of the panel dropped them, so an operator with a confirmed
        subscriber on the list saw "0 would go out" and no reason."""
        panel = _rendered("adminNewsletter.tsx")
        assert f"{reason}:" in panel

    def test_the_server_emits_no_reason_the_panel_cannot_say(self):
        """Read from the server, so a new reason fails here rather
        than reaching an operator as a bare word."""
        source = (ROOT / "src/delivery/brief_email.py").read_text(encoding="utf-8")
        emitted = set(re.findall(r'skipped_reason="([a-z_]+)"', source))
        panel = _rendered("adminNewsletter.tsx")
        block = panel[panel.index("const SKIPPED"):panel.index("};", panel.index("const SKIPPED"))]
        missing = [reason for reason in emitted if f"{reason}:" not in block]
        assert missing == [], f"{missing} would be shown as a bare word"

    def test_the_reason_is_actually_rendered(self):
        """Both branches -- the dry run and the real send. Checking
        only that the SKIPPED table exists passed with the render
        wrapped in a condition that is never true."""
        panel = _rendered("adminNewsletter.tsx")
        assert panel.count("{preview.skipped_reason ? (") == 2
        assert panel.count("SKIPPED[preview.skipped_reason]") == 2

    def test_an_unknown_reason_is_still_shown(self):
        """In both branches: the fallback appears twice, so asserting
        it once passed with one of them emptied."""
        panel = _rendered("adminNewsletter.tsx")
        assert panel.count("Reported reason: ${preview.skipped_reason}") == 2

    def test_a_failed_list_read_is_not_an_empty_list(self):
        """Sending on the strength of a failed read is the one thing
        that cannot be undone."""
        panel = _rendered("adminNewsletter.tsx")
        assert "list.isError" in panel
        assert "not the same as the list being" in panel


class TestTheListStaysPrivate:
    def test_the_route_serves_counts_and_not_addresses(self):
        source = (ROOT / "src/api/main.py").read_text(encoding="utf-8")
        block = source[source.index("def weekly_brief_subscriber_counts"):]
        block = block[:block.index("@app.")]
        assert "BriefSubscriber.email" not in block, (
            "a route that prints a political newsletter's subscriber "
            "addresses is a route that leaks"
        )
        assert "func.count" in block

    def test_the_panel_says_so(self):
        panel = _rendered("adminNewsletter.tsx")
        assert "deliberately not shown" in panel
