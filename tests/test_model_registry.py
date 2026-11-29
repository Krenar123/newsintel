# -*- coding: utf-8 -*-
"""Every table the product declares has to be in the metadata.

On 29 November 2026 two of them were not, and the consequence was not
a failed test. It was a tool giving a confident wrong answer and
somebody acting on it.

`src.operations.schema_repair` imported `src.models.database` and
nothing else, so `Base.metadata` held 39 of the product's 41 tables --
`alerts` and `alert_notifications` are declared in
`src.processing.alerts`. Asked what in the owner's database was not in
the models, it answered:

    table alerts is not in the models
    table alert_notifications is not in the models

Both are read by the API on every `GET /api/v1/alerts`. They were
dropped on the strength of that line, and the endpoint began returning
`500 (sqlite3.OperationalError) no such table: alerts`.

Nothing in the comparison was broken. It answered the question it was
asked -- what is here that is not in the metadata I happen to hold --
and that was read as a different question. The guards below are about
the metadata being whole, because a measuring instrument that is wrong
is worse than no instrument: it is believed.
"""

import pathlib
import re

import pytest
from sqlalchemy import create_engine, text

from src.models.database import (
    Base,
    MODEL_MODULES,
    create_all_tables,
    load_all_models,
)
from src.operations.schema_repair import inspect_drift

SRC = pathlib.Path(__file__).resolve().parents[1] / "src"
HOME = "src/models/database.py"


def _modules_declaring_tables() -> set[str]:
    """Every module under src/ with a `__tablename__` in it, as a dotted path."""
    found = set()
    for path in SRC.rglob("*.py"):
        if "__pycache__" in path.parts:
            continue
        text_ = path.read_text(encoding="utf-8")
        if re.search(r"^\s*__tablename__\s*=", text_, re.MULTILINE):
            relative = path.relative_to(SRC.parent).as_posix()
            found.add(relative)
    return found


def test_every_module_that_declares_a_table_is_registered():
    """The guard that would have caught it, and that catches the next one.

    Not a list of today's modules: it reads the tree. A new file with
    a `__tablename__` in it fails here until it is named in
    MODEL_MODULES, which is the only way `load_all_models` can be
    trusted to mean what it says.
    """
    declared = _modules_declaring_tables()
    registered = {HOME} | {
        name.replace(".", "/") + ".py" for name in MODEL_MODULES
    }

    missing = declared - registered
    assert not missing, (
        "These modules declare a table that nothing imports before the "
        "schema is compared. Add them to MODEL_MODULES in "
        f"{HOME}:\n  " + "\n  ".join(sorted(missing))
    )


def test_the_alert_tables_are_in_the_metadata():
    """Named, because these two are the ones it happened to."""
    load_all_models()

    assert "alerts" in Base.metadata.tables
    assert "alert_notifications" in Base.metadata.tables


def test_a_database_missing_them_is_told_to_add_them_not_to_keep_them(tmp_path):
    """The exact report that was misread, the right way round now.

    Before: "table alerts is not in the models" -- a line that reads as
    permission to drop it. After: "add table alerts" -- a line that
    reads as what it is, a table the product needs and the database
    has not got.
    """
    engine = create_engine(f"sqlite:///{tmp_path / 'missing.db'}")
    create_all_tables(engine)
    with engine.begin() as connection:
        connection.execute(text("DROP TABLE alert_notifications"))
        connection.execute(text("DROP TABLE alerts"))

    additive, by_hand = inspect_drift(engine)

    described = [line for _, line, _ in additive]
    assert "add table alerts" in described
    assert "add table alert_notifications" in described
    assert not [
        line for _, line, _ in by_hand if "alert" in line
    ], "a table the product reads must never be reported as surplus"


# A subprocess, and it has to be. `load_all_models` registers the
# tables on a module-level metadata object, so the first caller in a
# process fixes it for every caller after -- which means a test in
# this file cannot tell whether `inspect_drift` loads the models or
# merely benefits from something else having done it. Written in
# process, the guard below passed with the loading deleted. The child
# imports the repair tool and nothing else, exactly as
# `scripts/repair_schema.py` does.
_CHILD = """
import sys
sys.path.insert(0, {root!r})
from sqlalchemy import create_engine
from src.operations.schema_repair import inspect_drift

engine = create_engine({url!r})
additive, by_hand = inspect_drift(engine)
print("SURPLUS:" + ";".join(line for _, line, _ in by_hand))
print("MISSING:" + ";".join(line for _, line, _ in additive))
"""


def test_the_repair_tool_alone_in_a_process_still_sees_every_table(tmp_path):
    """What `scripts/repair_schema.py` actually does, in its own process.

    This is the one that matters. The script imports the repair module
    and nothing else; run that way on 29 November 2026 it called two
    live tables surplus. A process that has already imported the API
    cannot reproduce that, which is why this one has not.
    """
    import subprocess
    import sys

    database = tmp_path / "alone.db"
    engine = create_engine(f"sqlite:///{database}")
    create_all_tables(engine)
    engine.dispose()

    script = _CHILD.format(
        root=str(pathlib.Path(__file__).resolve().parents[1]),
        url=f"sqlite:///{database}",
    )
    result = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True, text=True,
        cwd=str(pathlib.Path(__file__).resolve().parents[1]),
    )

    assert result.returncode == 0, result.stderr
    surplus = next(
        line[len("SURPLUS:"):] for line in result.stdout.splitlines()
        if line.startswith("SURPLUS:")
    )
    missing = next(
        line[len("MISSING:"):] for line in result.stdout.splitlines()
        if line.startswith("MISSING:")
    )
    assert "alert" not in surplus, (
        "the repair tool, alone in a process, called a live table surplus: "
        + surplus
    )
    assert not missing, missing


def test_create_all_tables_does_not_depend_on_who_imported_what(tmp_path):
    """A caller that never heard of src.processing.alerts still gets them."""
    engine = create_engine(f"sqlite:///{tmp_path / 'blind.db'}")
    create_all_tables(engine)

    from sqlalchemy import inspect as sqlalchemy_inspect
    names = set(sqlalchemy_inspect(engine).get_table_names())

    assert {"alerts", "alert_notifications"} <= names


@pytest.mark.parametrize("table", ["alerts", "alert_notifications"])
def test_the_api_reads_these_tables(table):
    """Why the drop mattered. If these ever stop being read, this test
    should be deleted deliberately rather than quietly passing."""
    main = pathlib.Path(__file__).resolve().parents[1] / "src/api/main.py"
    source = main.read_text(encoding="utf-8")

    model = "Alert" if table == "alerts" else "AlertNotification"
    assert re.search(rf"\b{model}\b", source), (
        f"{model} is no longer referenced by the API"
    )
