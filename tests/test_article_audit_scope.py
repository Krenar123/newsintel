"""The audit panel and its bulk button must look at the same articles.

They did not. The panel requested the 12 most recent *scraped* articles
and printed "N flagged" beside a button labelled "Exclude Flagged"; the
button swept 25 articles across *every* ingestion method. Clicking it
next to "0 flagged" excluded two articles the operator had never seen,
and excluding an article removes it from the clusters, the risk scoring
and every client pack built afterwards.

The scope is one constant now. This test is here because a URL is easy
to tune on one line and forget on the other, which is how it happened.
"""

import pathlib
import re

import pytest

API = pathlib.Path(__file__).resolve().parent.parent / "frontend" / "src" / "api.ts"


@pytest.fixture(scope="module")
def source() -> str:
    return API.read_text(encoding="utf-8")


def test_the_scope_is_declared_once(source):
    assert re.search(r'const ARTICLE_AUDIT_SCOPE = "method=\w+&limit=\d+";', source)


@pytest.mark.parametrize("endpoint", ["admin/article-quality", "admin/articles/bulk-exclude-quality"])
def test_both_calls_use_it(source, endpoint):
    call = re.search(rf"`/api/v1/{re.escape(endpoint)}\?([^`]*)`", source)

    assert call, f"{endpoint} is no longer a template literal; did its scope get inlined?"
    assert "${ARTICLE_AUDIT_SCOPE}" in call.group(1), (
        f"{endpoint} sets its own scope instead of sharing the audit's"
    )


def test_neither_call_pins_a_scope_of_its_own(source):
    """A leftover method= or limit= beside the constant would win or lose
    depending on the server's query parsing, which is not a thing to
    leave to chance."""
    for endpoint in ("admin/article-quality", "admin/articles/bulk-exclude-quality"):
        call = re.search(rf"`/api/v1/{re.escape(endpoint)}\?([^`]*)`", source).group(1)
        literal = call.replace("${ARTICLE_AUDIT_SCOPE}", "")

        assert "method=" not in literal and "limit=" not in literal, call
