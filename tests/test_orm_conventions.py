"""Legacy SQLAlchemy entry points stay out of the codebase.

Not a style preference: a warning stream with known noise in it is a stream
nobody reads, and these were 98 of the 102 warnings a test run produced.
"""

import ast
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
SOURCE_DIRECTORIES = ("src", "scripts", "tests", "config", "migrations")


def _query_get_calls(source: str) -> list[int]:
    """Line numbers of ``session.query(Model).get(pk)``, the 1.x spelling."""
    return [
        node.lineno
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "get"
        and isinstance(node.func.value, ast.Call)
        and isinstance(node.func.value.func, ast.Attribute)
        and node.func.value.func.attr == "query"
    ]


def test_no_module_uses_the_legacy_query_get():
    offenders = [
        f"{path.relative_to(ROOT)}:{line}"
        for directory in SOURCE_DIRECTORIES
        for path in (ROOT / directory).rglob("*.py")
        for line in _query_get_calls(path.read_text(encoding="utf-8"))
    ]

    assert offenders == []


def test_the_guard_recognises_the_legacy_call():
    """A guard that matches nothing would pass forever."""
    assert _query_get_calls("db.query(Entity).get(entity_id)") == [1]
    assert _query_get_calls("db.get(Entity, entity_id)") == []
    assert _query_get_calls("payload.get('key')") == []
