"""A page must not read data from a query that never runs on that page.

Three separate bugs in this codebase have been this one shape. A client's
nav offered five pages whose queries were switched off. The admin's Create
User dropdown was empty unless you had visited the Clients page first. The
Facebook page picker on a client workspace was empty unless you had visited
Admin. Each looked like "there is no data" rather than "nobody asked for
it", which is why none of them were obvious.

React Query shares a cache by key, so the symptom depends on where the
reader has already been. That is also why it survives manual testing:
whoever checks has usually just been on the page that warms it.
"""

import pathlib
import re

import pytest

SRC = pathlib.Path(__file__).resolve().parent.parent / "frontend" / "src"
APP = SRC / "App.tsx"
# The operations and quality queries live in their own hook now. They are
# still gated per page and still read from App's view blocks, so the guard
# has to read both files or it passes by seeing nothing.
OPS_HOOK = SRC / "useOperationsData.ts"


def app_body() -> str:
    source = APP.read_text(encoding="utf-8")
    return source[source.index("export function App(") :]


def query_sources() -> str:
    return app_body() + "\n" + OPS_HOOK.read_text(encoding="utf-8")


def _object_literal(text: str, after: int) -> str:
    """The {...} passed to useQuery, by brace matching."""
    opening = text.index("{", after)
    depth = 0
    for index in range(opening, len(text)):
        if text[index] == "{":
            depth += 1
        elif text[index] == "}":
            depth -= 1
            if depth == 0:
                return text[opening : index + 1]
    raise AssertionError("unbalanced useQuery options")


def queries(text: str) -> dict[str, str]:
    """Query variable -> its whole enabled expression, newlines collapsed."""
    found = {}
    for match in re.finditer(r"const\s+(\w+)\s*=\s*useQuery", text):
        block = _object_literal(text, match.end())
        enabled = re.search(r"enabled:\s*(.+?),?\n\s*\}\s*\)?\s*$", block, re.S)
        if enabled:
            found[match.group(1)] = " ".join(enabled.group(1).split())
    return found


def view_blocks(text: str) -> dict[str, str]:
    lines = text.splitlines(keepends=True)
    marks = [
        (index, match.group(1))
        for index, line in enumerate(lines)
        if (match := re.search(r'\{view === "([a-z]+)" \?', line))
    ]
    blocks: dict[str, str] = {}
    for position, (index, name) in enumerate(marks):
        end = marks[position + 1][0] if position + 1 < len(marks) else len(lines)
        blocks[name] = blocks.get(name, "") + "".join(lines[index:end])
    return blocks


def derived_names(text: str) -> dict[str, list[str]]:
    names: dict[str, list[str]] = {}
    for match in re.finditer(r"const\s+(\w+)\s*=\s*(\w+)\.data\b", text):
        names.setdefault(match.group(2), []).append(match.group(1))
    return names


def test_the_parser_still_finds_the_queries():
    """If the dashboard is restructured this guard must fail loudly, not
    quietly pass by finding nothing to check."""
    found = queries(query_sources())

    assert len(found) >= 30, f"only parsed {len(found)} queries; the guard has gone blind"
    assert view_blocks(app_body()).keys() >= {"admin", "overview", "clients", "articles"}


def test_the_guard_covers_the_operations_hook():
    """These moved out of App once already, and took the guard's sight with
    them until this test was added."""
    in_hook = queries(OPS_HOOK.read_text(encoding="utf-8"))

    assert {"schedulerStatus", "sourceHealth", "articleQuality"} <= set(in_hook)


def test_no_page_reads_a_query_that_does_not_run_there():
    text = query_sources()
    blocks = view_blocks(app_body())
    derived = derived_names(text)

    gaps = []
    for query, enabled in queries(text).items():
        data_names = derived.get(query, [])
        if not data_names:
            continue
        # Only current-view gates can produce this bug. canSeeView() asks
        # which pages the user is allowed, not which one is open.
        current_view_gated = (
            "adminDataFor" in enabled
            or ".includes(view)" in enabled
            or re.search(r'view === "[a-z]+"', enabled)
        )
        if not current_view_gated:
            continue

        if "adminDataFor" in enabled or ".includes(view)" in enabled:
            runs_on = set(re.findall(r'"([a-z]+)"', enabled))
        else:
            runs_on = set(re.findall(r'view === "([a-z]+)"', enabled))

        read_on = {
            view
            for view, block in blocks.items()
            for name in data_names
            if re.search(rf"\b{re.escape(name)}\b", block)
        }
        missing = read_on - runs_on
        if missing:
            gaps.append(f"{query} is read on {sorted(missing)} but only runs on {sorted(runs_on)}")

    assert gaps == [], "\n".join(gaps)


@pytest.mark.parametrize("enabled,runs_on", [
    ('adminDataFor("admin", "clients")', {"admin", "clients"}),
    ('staffAccess && ["clients", "admin"].includes(view)', {"clients", "admin"}),
    ('currentUser?.role === "admin" && view === "admin"', {"admin"}),
])
def test_the_guard_reads_each_gate_style(enabled, runs_on):
    """A matcher that understood none of these would pass forever."""
    if "adminDataFor" in enabled or ".includes(view)" in enabled:
        parsed = set(re.findall(r'"([a-z]+)"', enabled))
    else:
        parsed = set(re.findall(r'view === "([a-z]+)"', enabled))

    assert parsed == runs_on


def hook_returns() -> list[str]:
    """The names useOperationsData hands back to App."""
    source = OPS_HOOK.read_text(encoding="utf-8")
    block = source[source.rindex("return {") : source.rindex("}")]
    return re.findall(r"^\s{4}(\w+),$", block, re.M)


def test_the_hook_hands_back_nothing_app_stops_reading():
    """A panel that moves into its own file takes its query with it, and
    the hook's copy is easy to leave behind. That copy is not merely dead:
    it declares the same query key with a different enabled gate, so which
    one wins depends on which mounts first.

    Three were found this way after the entity review and attack review
    panels moved out -- entity-review, entity-lexicon-coverage and
    attack-review-queue were all being declared twice.
    """
    app = app_body()

    unread = [
        name
        for name in hook_returns()
        if not re.search(rf"\b{re.escape(name)}\b", app.replace(f"    {name},\n", "", 1))
    ]

    assert unread == [], f"useOperationsData returns {unread}, which App never reads"


def test_a_query_key_is_declared_in_one_place():
    """Two components may share a key on purpose -- that is how React Query
    serves one request to two readers. Two *declarations* with different
    gates is the accident.

    "Declaration" means a `useQuery`. An earlier version of this took
    any `queryKey:` within four hundred characters of an `enabled:`,
    so a component invalidating another's query -- which is the
    correct way to make the dashboard reload after its watchlist
    changes -- was reported as a second declaration.
    """
    gated = {}
    for path in sorted(SRC.glob("*.ts*")):
        text = path.read_text(encoding="utf-8")
        for match in re.finditer(r'queryKey:\s*\["([a-z-]+)"', text):
            # Only a `useQuery` declares anything. `invalidateQueries`
            # and `setQueryData` name the same key on purpose -- that
            # is how one component tells another's query to refetch --
            # and counting those made this fail on a watchlist editor
            # asking the dashboard to reload, which is the behaviour
            # it is supposed to protect.
            opener = text.rfind("useQuery(", 0, match.start())
            other = max(
                text.rfind("invalidateQueries(", 0, match.start()),
                text.rfind("setQueryData(", 0, match.start()),
                text.rfind("removeQueries(", 0, match.start()),
                text.rfind("getQueryData(", 0, match.start()),
            )
            if opener < 0 or other > opener:
                continue
            block = text[opener : match.start() + 400]
            if "enabled:" in block:
                gated.setdefault(match.group(1), []).append(path.name)

    clashes = {
        key: sorted(set(files))
        for key, files in gated.items()
        if len(set(files)) > 1
    }

    assert clashes == {}, f"same key gated differently in two files: {clashes}"
