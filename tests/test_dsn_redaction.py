"""A database password must not reach a terminal.

Six scripts printed `settings.database_url` straight out. In
development that string is `sqlite:///data/newsintel.db` and holds no
secret, which is why this survived the whole project. On 4 December
2026 the first production deployment ran `repair_schema.py --apply`
and it printed the Postgres password in full, into a chat.

The unit tests below cover the helper. The last class is the one that
matters: it reads every script in the tree, finds the f-strings that
interpolate a URL, and fails on any that is not wrapped -- so a
*seventh* script added next year is caught too.
"""

import ast
import re
from pathlib import Path

import pytest

from src.operations.dsn import redact_url

ROOT = Path(__file__).resolve().parent.parent
SECRET = "s3cr3t-" + "x" * 33


class TestItRemovesThePassword:
    def test_a_postgres_url_keeps_everything_but_the_password(self):
        out = redact_url(f"postgresql://newsintel:{SECRET}@db:5432/newsintel")
        assert SECRET not in out
        assert out == "postgresql://newsintel:***@db:5432/newsintel"

    def test_the_driver_suffix_survives(self):
        out = redact_url(f"postgresql+psycopg://u:{SECRET}@db:5432/d")
        assert out.startswith("postgresql+psycopg://")
        assert SECRET not in out

    def test_an_ipv6_host_is_still_a_url_afterwards(self):
        out = redact_url(f"postgresql://u:{SECRET}@[::1]:5432/d")
        assert out == "postgresql://u:***@[::1]:5432/d"

    def test_a_percent_encoded_password_is_removed_too(self):
        """urlsplit decodes `%40` to `@`. A redactor that worked by
        string replacement on the raw text would miss this one."""
        out = redact_url("postgresql://u:p%40ss%3Aword@db/newsintel")
        assert "p%40ss" not in out and "p@ss" not in out
        assert out == "postgresql://u:***@db/newsintel"

    def test_sqlite_is_returned_unchanged(self):
        url = "sqlite:///data/newsintel.db"
        assert redact_url(url) == url

    def test_no_password_is_returned_unchanged(self):
        url = "postgresql://newsintel@db:5432/newsintel"
        assert redact_url(url) == url

    @pytest.mark.parametrize("bad", ["", "not a url", "://", "postgresql://"])
    def test_rubbish_does_not_raise(self, bad):
        redact_url(bad)


class TestNoScriptPrintsAnUnredactedUrl:
    """Reads the source of every script, not a list of known ones."""

    URLISH = re.compile(r"(database_url|\bdsn\b)", re.IGNORECASE)

    def _is_database_url(self, expr: str) -> bool:
        """`url` as a bare local is a connection string in every script
        that has one. `response.url` and `article.url` are web
        addresses and must not be flagged -- the first draft of this
        guard matched any attribute called `url` and reported two
        scripts that print the page they just fetched."""
        return expr == "url" or bool(self.URLISH.search(expr))

    def _offenders(self):
        bad = []
        for path in sorted((ROOT / "scripts").rglob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"), str(path))
            for node in ast.walk(tree):
                if not (isinstance(node, ast.Call)
                        and isinstance(node.func, ast.Name)
                        and node.func.id == "print"):
                    continue
                for arg in node.args:
                    if not isinstance(arg, ast.JoinedStr):
                        continue
                    for piece in arg.values:
                        if not isinstance(piece, ast.FormattedValue):
                            continue
                        expr = ast.unparse(piece.value)
                        if not self._is_database_url(expr):
                            continue
                        if expr.startswith("redact_url("):
                            continue
                        bad.append(
                            f"{path.relative_to(ROOT)}:{node.lineno}: "
                            f"print(... {{{expr}}} ...)"
                        )
        return bad

    def test_every_url_that_is_printed_goes_through_redact_url(self):
        offenders = self._offenders()
        assert not offenders, (
            "these print a database URL without masking the password:\n  "
            + "\n  ".join(offenders)
        )

    def test_the_scan_can_actually_see_a_violation(self):
        """A guard that matches nothing passes forever. This proves the
        AST walk above finds the shape it is looking for."""
        source = 'print(f"database: {settings.database_url}")\n'
        tree = ast.parse(source)
        found = [
            ast.unparse(piece.value)
            for node in ast.walk(tree)
            if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "print"
            for arg in node.args if isinstance(arg, ast.JoinedStr)
            for piece in arg.values if isinstance(piece, ast.FormattedValue)
        ]
        assert found == ["settings.database_url"]
        assert self._is_database_url(found[0])
        assert self._is_database_url("url")
        assert not self._is_database_url("response.url")
        assert not self._is_database_url("article.url")
