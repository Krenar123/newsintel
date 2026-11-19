"""What a watchlist value means, in one place, for SQL and for memory.

A client follows one thing under several names: the full name, the
abbreviation, the Latin spelling a diaspora portal uses. The field
they write that in is a single string, and before this module it meant
two different things depending on which code read it.

Two call sites -- the dashboard list and the per-item view -- AND-ed
the words of the value together. That is right for a phrase, because
"јавна набавка" should not be pulled in by an article that only says
"јавна", and it is silently wrong for a list of alternatives, because
no article contains every spelling of a name at once. Four other call
sites -- the alert match, the digest, and both halves of risk scoring
-- tested the whole value as a literal substring instead, so a phrase
that the dashboard found in "Јавната набавка" was invisible to the
risk score, and the same row answered the same question two ways.

So a value is a list of alternatives, separated by commas, semicolons,
pipes or newlines, and any one of them counts. That is already how an
Alert stores its ``keywords``; the watchlist was the odd one out. Each
alternative is a phrase whose words must all appear, which is the rule
``src.search.predicates`` exists to explain: Macedonian inflects the
last word of a phrase, so requiring the words beats requiring the
string.

A value containing none of those separators is one alternative, so
every value written before this module behaves exactly as it did.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Optional

from src.search.normalization import search_variants

# Comma, semicolon, pipe, slash and newline. Not whitespace: a value
# is allowed to be a phrase, and "јавна набавка" is one thing.
_SEPARATORS = re.compile(r"[,;|/\n\r]+")

_WORD_RE = re.compile(r"[^\W_]+", re.UNICODE)

# How many alternatives one value may list. The SQL side expands each
# alternative into its transliterated variants and keeps at most 24 of
# them, so a longer list would be cut there instead -- quietly, and in
# the middle, which is how a watchlist comes to match less than it says
# it does. The limit is refused at the door instead; two items track
# more names than one ever will.
MAX_ALTERNATIVES = 8


def watchlist_terms(*values: Optional[str]) -> list[str]:
    """The alternatives a watchlist value stands for, in written order.

    Accepts several fields -- normally ``item.value`` and ``item.label``
    -- and flattens them into one list without duplicates, because a
    label is itself one more name for the same thing.

    Capped at ``MAX_ALTERNATIVES`` per field. Values created through the
    API cannot exceed it; one written straight into the database can, and
    is better truncated here than expanded into a query that drops part
    of itself further down.
    """
    terms: list[str] = []
    seen: set[str] = set()
    for value in values:
        for part in _SEPARATORS.split(str(value or "")):
            term = " ".join(part.split())
            key = term.casefold()
            if not term or key in seen:
                continue
            if len(terms) >= MAX_ALTERNATIVES:
                return terms
            seen.add(key)
            terms.append(term)
    return terms


def too_many_alternatives(*values: Optional[str]) -> int:
    """How many alternatives these fields list, if that is more than allowed.

    Zero when they are fine, so a caller can refuse them and say the real
    number rather than the number that would have been kept. The limit is
    on the total across the fields, because the expansion downstream caps
    the total too.
    """
    listed = sum(
        len([part for part in _SEPARATORS.split(str(value or "")) if part.strip()])
        for value in values
    )
    return listed if listed > MAX_ALTERNATIVES else 0


def matched_term(text: Optional[str], terms: Iterable[str]) -> Optional[str]:
    """The first alternative present in ``text``, or None.

    In-memory counterpart of ``article_text_match``. A term matches when
    every one of its words appears, in any of the term's transliterated
    variants -- the same rule the SQL side applies, so a count taken here
    and a count taken in the database agree.
    """
    haystack = (text or "").casefold()
    if not haystack:
        return None
    for term in terms:
        if not term:
            continue
        for variant in search_variants(term):
            tokens = _WORD_RE.findall(variant.casefold())
            if tokens and all(token in haystack for token in tokens):
                return term
    return None


def text_matches_terms(text: Optional[str], terms: Iterable[str]) -> bool:
    """Whether any alternative is present in ``text``."""
    return matched_term(text, terms) is not None
