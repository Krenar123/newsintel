# -*- coding: utf-8 -*-
"""The jobs an operator was expected to remember, with a screen.

Three admin routes had no caller and two of them are in the project
notes as "re-run after any change to the registry" -- work somebody
is supposed to remember, with no reminder and no way to do it.

All three change data or send mail, and all three already take the
harmless side by default on the server. `frontend/src/dryRunAction.tsx`
is that discipline in one place rather than copied per panel: the
preview is the ordinary path, the real run is not rendered until a
preview has counted something, and anything that makes the preview
stale takes it away again.
"""

import json
import pathlib
import re

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend/src"


def _rendered(path: str) -> str:
    body = (FRONTEND / path).read_text(encoding="utf-8")
    body = re.sub(r"/\*.*?\*/", " ", body, flags=re.DOTALL)
    return re.sub(r"^\s*//.*$", " ", body, flags=re.MULTILINE)


class TestTheRoutesHaveCallers:
    @pytest.mark.parametrize("route", [
        "/api/v1/admin/entities/recanonicalize",
        "/api/v1/admin/watchlist/resolve",
        "/api/v1/admin/briefs/daily/send",
        "/api/v1/admin/entities/review/summary",
    ])
    def test_it_is_called(self, route):
        assert route in _rendered("api.ts")

    def test_the_panel_is_mounted(self):
        app = _rendered("App.tsx")
        assert 'from "./adminMaintenance"' in app
        assert re.search(r"<AdminMaintenance[\s/>]", app)


class TestLookBeforeYouChangeIt:
    """The server's own defaults are documented and deliberate --
    "rewriting the column every lookup depends on is not something
    to discover afterwards". A screen can undo all of that by wiring
    one button to the apply call."""

    def test_the_client_cannot_default_any_of_them(self):
        client = _rendered("api.ts")
        for signature in (
            "recanonicaliseEntities: (dryRun: boolean)",
            "resolveWatchlistNames: (apply: boolean",
            "sendDailyBriefs: (dryRun: boolean",
        ):
            assert signature in client, f"{signature} may be omitted"

    def test_the_real_run_is_not_rendered_until_a_preview(self):
        shared = _rendered("dryRunAction.tsx")
        assert "{armed ? (" in shared
        assert "useState(false)" in shared

    def test_only_a_preview_that_counted_something_arms_it(self):
        shared = _rendered("dryRunAction.tsx")
        assert "setArmed(countOf(result) > 0)" in shared

    def test_a_failure_disarms_it(self):
        shared = _rendered("dryRunAction.tsx")
        for handler in ("dryRun", "apply"):
            start = shared.index(f"const {handler} = useMutation(")
            error_at = shared.index("onError:", start)
            block = shared[error_at:shared.index("\n  });", error_at)]
            assert "disarm(" in block, f"a failure in {handler} leaves it armed"

    def test_applying_disarms_it(self):
        """The count is spent once it has been applied."""
        shared = _rendered("dryRunAction.tsx")
        start = shared.index("const apply = useMutation(")
        block = shared[start:shared.index("\n  });", start)]
        assert "disarm()" in block

    def test_the_confirmation_says_the_number_and_that_it_is_final(self):
        panel = _rendered("adminMaintenance.tsx")
        assert panel.count("cannot be undone") >= 2
        shared = _rendered("dryRunAction.tsx")
        assert "{confirm(count)}" in shared
        # Rendered beside the pending label, not on its own line.
        assert "applyLabel(count)" in shared


class TestOneImplementationNotFour:
    def test_each_job_uses_the_shared_control(self):
        panel = _rendered("adminMaintenance.tsx")
        assert panel.count("<DryRunAction") == 3

    def test_the_panel_has_no_arming_logic_of_its_own(self):
        """A second copy of this is how one of the four comes to be
        wired straight to the apply call."""
        panel = _rendered("adminMaintenance.tsx")
        assert "setArmed" not in panel
        assert "useState" not in panel


class TestItReportsWhatTheRouteActuallyReturns:
    #: Measured against the running API. The first draft of these
    #: types invented four fields that do not exist and missed six
    #: that do, and the build is what said so.
    SHAPES = {
        "RecanonicaliseReport": ["dry_run", "entities", "stale", "rewritten", "merges"],
        "WatchlistResolveReport": ["country_code", "applied", "considered",
                                   "resolved", "ambiguous", "unresolved"],
        "DailyBriefSendReport": ["considered", "sent", "failed",
                                 "skipped_no_address", "skipped_opted_out",
                                 "dry_run"],
        "EntityReviewSummary": ["total_queued", "corroborated", "repeated", "thin"],
    }

    @pytest.mark.parametrize("name", list(SHAPES))
    def test_the_type_matches_the_route(self, name):
        client = _rendered("api.ts")
        start = client.index(f"export type {name} = {{")
        block = client[start:client.index("};", start)]
        for field in self.SHAPES[name]:
            assert f"{field}" in block, f"{name} is missing {field}"

    def test_the_daily_send_reports_both_reasons_it_held_somebody_back(self):
        """An address missing and an opt-out are different problems
        and the operator can fix one of them. The first draft read a
        `skipped_reason` that the weekly send has and this one does
        not; the build said so."""
        panel = _rendered("adminMaintenance.tsx")
        # Each appears twice -- the test for it and the number in
        # the sentence -- so asserting presence once passed with one
        # of them swapped for an unrelated field.
        assert panel.count("report.skipped_no_address") == 2
        assert panel.count("report.skipped_opted_out") == 2
        assert "skipped_reason" not in panel

    def test_a_failed_queue_read_is_not_an_empty_queue(self):
        panel = _rendered("adminMaintenance.tsx")
        assert "review.isError" in panel
        assert "not the same as the queue" in panel


class TestTheWordsAreForAPage:
    def test_no_backticks_leak_into_the_prose(self):
        """This is a page, not a README: a backtick renders as the
        character it is.

        Only the prose the operator reads -- the `label` and
        `detail` props. The first version of this matched anything
        between double quotes, which in a .tsx file is mostly JSX
        and template literals, and it failed on five of those.
        """
        panel = _rendered("adminMaintenance.tsx")
        prose = re.findall(r'(?:label|detail)=\{?\s*"((?:[^"\\]|\\.)*)"', panel)
        prose += re.findall(r'\+ "((?:[^"\\]|\\.)*)"', panel)
        offenders = [line for line in prose if "`" in line]
        assert offenders == [], offenders
