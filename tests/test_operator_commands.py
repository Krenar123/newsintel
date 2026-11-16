"""A command the console prints is a command somebody will paste.

Three admin panels hard-coded `.\\venv\\Scripts\\python.exe` and
backslash script paths, and a fourth told the operator to open Task
Manager. On the POSIX hosts this product deploys to, every one of them
was a line that could only fail -- printed directly beneath the problem
it was supposed to fix, where it looks like the answer.
"""

import pathlib
import re
import sys

import pytest

from src.api import main


SOURCE = (
    pathlib.Path(__file__).resolve().parents[1] / "src" / "api" / "main.py"
).read_text(encoding="utf-8")

WINDOWS_INTERPRETER = re.compile(r"venv\\\\+Scripts\\\\+python\.exe")


def test_the_command_runs_the_interpreter_this_process_runs():
    """Not "a python" -- the one serving the page, which is the one with
    the project's dependencies installed."""
    command = main.operator_command("backfill_search_text.py", "--force")

    if sys.platform.startswith("win"):
        assert command.startswith(".\\venv\\Scripts\\python.exe")
        assert "scripts\\backfill_search_text.py" in command
    else:
        assert command.startswith(sys.executable + " ")
        assert "scripts/backfill_search_text.py" in command
    assert command.endswith(" --force")


@pytest.mark.skipif(
    sys.platform.startswith("win"), reason="the Windows spelling is correct there"
)
def test_no_panel_prints_a_windows_interpreter_on_a_posix_host():
    """The regression in its observable form: whatever the API hands the
    console, it must not name an interpreter this host does not have."""
    printed = [
        main.operator_command("backfill_search_text.py", "--force"),
        main.operator_command("audit_article_quality.py", "--country", "mk"),
        main.operator_command("scheduler.py", "--country", "mk"),
    ]

    offenders = [line for line in printed if "Scripts\\python.exe" in line or "\\" in line]

    assert not offenders, (
        "A POSIX host was handed a Windows command line: " + "; ".join(offenders)
    )


def test_the_windows_spelling_lives_only_in_the_helper():
    """The literal is allowed to exist once, inside the branch that asks
    the host what it is. Anywhere else it is a command for somebody
    else's machine."""
    occurrences = WINDOWS_INTERPRETER.findall(SOURCE)

    assert len(occurrences) <= 1, (
        f"`venv\\Scripts\\python.exe` appears {len(occurrences)} times in "
        "main.py; every copy outside operator_command() is a panel printing "
        "a command that cannot run on a POSIX deployment."
    )


def test_the_helper_asks_the_host_what_it_is():
    """Without the platform check the helper is just the old literal with
    a function around it."""
    body = re.search(
        r"def operator_command\(.*?\n(?=\n\n|\ndef |\nclass )", SOURCE, re.S
    )
    assert body, "operator_command() is gone from main.py"

    assert "sys.platform" in body.group(0), (
        "operator_command() no longer branches on the platform, so it "
        "spells every command the same way everywhere."
    )
