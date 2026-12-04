"""A database password must not reach a terminal.

Six scripts printed `settings.database_url` unmasked. On 4 December
2026 the first production deployment ran `repair_schema.py --apply`
and it printed the Postgres password in full, into a chat.

The first guard written for that caught those six and missed two
more, because it was built on how the variables were *spelled*:

  * it only inspected f-strings, so `print(" ".join(command))` in
    `backup_database.py` -- where `command` is a list holding the DSN
    -- was invisible to it;
  * its name pattern knew `database_url` and a bare `url`, so
    `dump_url` and `restore_url` sailed past.

Password number two was leaked by the second of those, twenty minutes
after the first was fixed.

So this does not match names. It propagates taint: anything derived
from a connection string is a connection string, through assignment,
f-strings, list and tuple building, `.replace()`, `str()` and
`" ".join()`. Then it fails on any `print` whose arguments are
tainted and not wrapped in `redact_url`.
"""

import ast
import textwrap
from pathlib import Path

import pytest

from src.operations.dsn import redact_url

ROOT = Path(__file__).resolve().parent.parent
SECRET = "s3cr3t-" + "x" * 33

#: Where a connection string enters a script. Taint spreads from
#: these and nowhere else. An earlier version also seeded a bare
#: `url`, which is a connection string in the database scripts and a
#: web address in half a dozen others; combined with transitive
#: propagation it tainted most of the tree and reported 40 false
#: positives. Rooting it at the real source costs nothing: every
#: script that holds a DSN gets it from one of these.
SOURCES = {
    "settings.database_url",
    "args.database_url",
    "database_url",
    "dsn",
}


#: Calls that hand back the string they were given, so a DSN survives
#: them. Anything not listed returns some other object: `get_engine(url)`
#: yields an Engine, and an Engine does not print its password. An
#: earlier version propagated through every call, so `engine` was
#: tainted, then `session`, then the row counts derived from it, and
#: the guard reported most of the tree.
STRINGY_FUNCS = {"str", "repr", "format"}
STRINGY_METHODS = {
    "replace", "strip", "lstrip", "rstrip", "format", "join",
    "lower", "upper", "removeprefix", "removesuffix", "split", "encode",
}


class Tainted(ast.NodeVisitor):
    """Names in one module that hold, or are built from, a DSN."""

    def __init__(self):
        self.names = set(SOURCES)

    def is_tainted(self, node) -> bool:
        """True if the *string* of a DSN can reach `node`.

        Walks the shapes that carry a string along and stops at the
        ones that do not. Written by hand rather than with `ast.walk`
        so that `redact_url(...)` is skipped together with its
        arguments -- `ast.walk` cannot prune, and the version that
        used it flagged every call site that was already fixed.
        """
        if node is None:
            return False
        if isinstance(node, ast.Call):
            if _is_redact(node):
                return False
            func = node.func
            if isinstance(func, ast.Name) and func.id in STRINGY_FUNCS:
                return any(self.is_tainted(a) for a in node.args)
            if isinstance(func, ast.Attribute) and func.attr in STRINGY_METHODS:
                return (self.is_tainted(func.value)
                        or any(self.is_tainted(a) for a in node.args))
            return False
        if isinstance(node, ast.Name):
            return node.id in self.names
        if isinstance(node, ast.Attribute):
            return ast.unparse(node) in self.names
        if isinstance(node, ast.JoinedStr):
            return any(self.is_tainted(v) for v in node.values)
        if isinstance(node, ast.FormattedValue):
            return self.is_tainted(node.value)
        if isinstance(node, ast.BinOp):
            return self.is_tainted(node.left) or self.is_tainted(node.right)
        if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
            return any(self.is_tainted(e) for e in node.elts)
        if isinstance(node, ast.BoolOp):
            return any(self.is_tainted(v) for v in node.values)
        if isinstance(node, ast.IfExp):
            return self.is_tainted(node.body) or self.is_tainted(node.orelse)
        if isinstance(node, (ast.Subscript, ast.Starred)):
            return self.is_tainted(node.value)
        return False

    def visit_Assign(self, node):
        """Taint the target only when the value carries a DSN.

        The first version of this forgot the `is_tainted` test and
        tainted the target of *every* assignment in the file, so the
        guard reported 40 scripts, almost all of them printing row
        counts and file paths.
        """
        if self.is_tainted(node.value):
            for target in node.targets:
                for name in ast.walk(target):
                    if isinstance(name, ast.Name):
                        self.names.add(name.id)
        self.generic_visit(node)


def _is_redact(call: ast.Call) -> bool:
    func = call.func
    return (isinstance(func, ast.Name) and func.id == "redact_url") or (
        isinstance(func, ast.Attribute) and func.attr == "redact_url"
    )


def _unredacted_prints(source: str, label: str):
    """Every `print` in `source` that puts a DSN on a terminal."""
    tree = ast.parse(source, label)

    taint = Tainted()
    for _ in range(5):                       # assignments can chain
        before = set(taint.names)
        taint.visit(tree)
        if taint.names == before:
            break

    bad = []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "print"):
            continue
        for arg in node.args:
            if _is_redact(arg) if isinstance(arg, ast.Call) else False:
                continue
            if taint.is_tainted(arg):
                bad.append(f"{label}:{node.lineno}: print({ast.unparse(arg)[:70]})")
                break
    return bad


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
        assert redact_url(f"postgresql://u:{SECRET}@[::1]:5432/d") == \
            "postgresql://u:***@[::1]:5432/d"

    def test_a_percent_encoded_password_is_removed_too(self):
        out = redact_url("postgresql://u:p%40ss%3Aword@db/newsintel")
        assert "p%40ss" not in out and "p@ss" not in out
        assert out == "postgresql://u:***@db/newsintel"

    def test_sqlite_is_returned_unchanged(self):
        assert redact_url("sqlite:///data/newsintel.db") == "sqlite:///data/newsintel.db"

    def test_no_password_is_returned_unchanged(self):
        url = "postgresql://newsintel@db:5432/newsintel"
        assert redact_url(url) == url

    @pytest.mark.parametrize("bad", ["", "not a url", "://", "postgresql://"])
    def test_rubbish_does_not_raise(self, bad):
        redact_url(bad)


class TestTheScanSeesTheShapesThatGotThrough:
    """Both real leaks, as the smallest source that reproduces them,
    plus the cases that must NOT be flagged."""

    def test_it_catches_an_fstring(self):
        src = 'print(f"database: {settings.database_url}")\n'
        assert _unredacted_prints(src, "x.py")

    def test_it_catches_a_renamed_variable(self):
        """`restore_url`. The name-matching guard missed this and it
        leaked the second password."""
        src = textwrap.dedent("""
            restore_url = database_url.replace("a", "b", 1)
            print(f"Run: pg_restore --dbname {restore_url} {backup}")
        """)
        assert _unredacted_prints(src, "x.py")

    def test_it_catches_a_dsn_inside_a_joined_list(self):
        """`print(" ".join(command))`. Not an f-string, so the first
        guard never looked at it."""
        src = textwrap.dedent("""
            dump_url = database_url.replace("a", "b", 1)
            command = ["pg_dump", "--file", str(target), dump_url]
            print(" ".join(command))
        """)
        assert _unredacted_prints(src, "x.py")

    def test_it_accepts_a_redacted_fstring(self):
        src = 'print(f"database: {redact_url(settings.database_url)}")\n'
        assert not _unredacted_prints(src, "x.py")

    def test_it_accepts_a_redacted_value_carried_in_a_variable(self):
        src = textwrap.dedent("""
            shown = redact_url(database_url)
            print(f"database: {shown}")
        """)
        assert not _unredacted_prints(src, "x.py")

    def test_it_leaves_web_addresses_alone(self):
        """`response.url` and `article.url` are pages that were just
        fetched. A guard that fires on the wrong thing is the same
        defect wearing a test suite."""
        src = textwrap.dedent("""
            print(f"fetched {response.url}")
            print(f"skipped {article.url}")
        """)
        assert not _unredacted_prints(src, "x.py")


class TestNoScriptPrintsAnUnredactedUrl:
    def test_every_script_in_the_tree(self):
        offenders = []
        for path in sorted((ROOT / "scripts").rglob("*.py")):
            offenders += _unredacted_prints(
                path.read_text(encoding="utf-8"), str(path.relative_to(ROOT))
            )
        assert not offenders, (
            "these put a database URL on a terminal unmasked:\n  "
            + "\n  ".join(offenders)
        )


class TestThePasswordIsNotInArgvEither:
    """`subprocess.run([... dump_url])` puts the password in the
    process table, where any user on the box can read it with `ps`.
    The password goes in the environment instead."""

    def test_no_script_passes_a_dsn_as_a_command_argument(self):
        offenders = []
        for path in sorted((ROOT / "scripts").rglob("*.py")):
            source = path.read_text(encoding="utf-8")
            tree = ast.parse(source, str(path))
            taint = Tainted()
            for _ in range(5):
                before = set(taint.names)
                taint.visit(tree)
                if taint.names == before:
                    break
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                name = ast.unparse(node.func)
                if name not in {"subprocess.run", "subprocess.call",
                                "subprocess.check_call", "subprocess.Popen",
                                "subprocess.check_output"}:
                    continue
                if node.args and taint.is_tainted(node.args[0]):
                    offenders.append(
                        f"{path.relative_to(ROOT)}:{node.lineno}: {name}(...)"
                    )
        assert not offenders, (
            "these put a database URL in argv, visible in `ps`:\n  "
            + "\n  ".join(offenders)
        )
