"""Deterministic, multilingual evidence retrieval for grounded intelligence."""

from __future__ import annotations

import datetime
import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Iterable, Optional

from src.clock import utc_now
from src.search.normalization import normalize_text, search_variants


_TOKEN_RE = re.compile(r"[\w\u0400-\u04ff]+", flags=re.UNICODE)

# The words a question is asked with, as against the words it is about.
#
# "Што е кажано за мене оваа недела?" has no subject in it at all: every
# word belongs to the asking. Left in the query they are what gets
# searched for, and on the real corpus "недела" found an article about
# Sunday as a working day, "оваа" found a bear in a library, and the
# client was shown both under a confidence of "high".
#
# This is a list, and a list is the few somebody thought of -- which is
# why `rank_documents` also drops any term that turns out to match most
# of the permitted articles, whether or not it is written here. Between
# them: the ones we knew about, and the ones we did not.
#
# A word here is unreachable as a search term. `недела` is both "week"
# and "Sunday", and a client asking about the Sunday trading debate by
# that word alone will not find it; they will find it by Дурмиши, by
# неработен ден, or by the watchlist item that put it on their screen.
_ASKING_WORDS_EN = {
    "a", "about", "all", "am", "and", "any", "anything", "are", "as", "at",
    "attention", "be", "been", "before", "behind", "being", "between", "but",
    "by", "can",
    "come", "comes", "could", "coverage", "did", "do", "does", "driving",
    "drive", "drives", "for", "from", "had", "has", "have", "happened",
    "happening", "here", "how", "in", "into", "is", "it", "its", "latest",
    "me", "mention", "mentions", "more", "most", "my", "need", "needs",
    "needed", "new", "news", "now", "of", "on", "once", "or", "other", "our",
    "out", "over", "please", "recent", "said", "say", "says", "should",
    "show", "single", "some", "story", "stories", "tell", "than", "that",
    "the",
    "their", "then", "there", "these", "they", "this", "to", "today", "top",
    "up", "us", "was", "we", "week", "weeks", "were", "what", "when",
    "where", "which", "while", "who", "why", "will", "with", "would", "you",
    "your",
    # The kind of answer wanted, not the subject of it. A client asking
    # which outlets are driving something is not asking for articles
    # about outlets.
    "account", "accounts", "client", "clients", "outlet", "outlets",
    "portal", "portals", "publish", "risk", "risks", "safe", "safely",
    "source", "sources", "write", "writes", "writing", "written",
}
_ASKING_WORDS_MK = {
    "а", "ама", "би", "беше", "биде", "биле", "било", "во", "го", "ги",
    "да", "дали", "денес", "до", "за", "зад", "зошто", "и", "или", "има",
    "имаат", "ја", "кажа", "кажано", "кажи", "каде", "кај", "како", "кога",
    "кои", "кој", "која", "кон", "ли", "ме", "мене", "ми", "мои", "мој",
    "моја", "може", "многу", "му", "на", "нас", "наш", "наша", "наши", "не",
    "недела", "нешто", "ни", "ништо", "но", "нов", "нова", "ново", "ова",
    "оваа", "овие", "овој", "од", "по", "покажи", "порано", "пред", "при",
    "само", "се", "сега", "си", "сите", "случи", "случило", "случува",
    "со", "според", "стои", "та", "тоа", "треба", "уште", "што", "ќе",
    # As above: the shape of the answer, not its subject. The verbs
    # belong to the question too -- "Кои портали го движат X" and "Што
    # пишуваат за X" are the templates the dashboard writes, and
    # "движат" is not something a client is asking to read about.
    "движат", "движи", "извор", "извори", "медиум", "медиуми",
    "објавуваат", "пишува", "пишуваа", "пишуваат", "пишуваше",
    "портал", "портали", "пренесуваат", "спомнува", "сторија", "стории",
}
_ASKING_WORDS_SQ = {
    "a", "cila", "cilat", "cili", "dhe", "diçka", "dicka", "do", "e", "edhe",
    "është", "eshte", "flasin", "flet", "i", "janë", "jane", "javë", "jave",
    "ka", "kanë", "kane", "kjo", "ku", "kur", "kush", "këtë", "kete", "me",
    "mua", "ndodhur", "ndonjë", "ndonje", "nga", "nuk", "për", "per", "po",
    "pse", "që", "qe", "sa", "shkruajnë", "shkruajne", "si", "sot", "së",
    "se", "ta", "tani", "te", "tek", "të", "thënë", "thene", "unë", "une",
    "çfarë", "cfare", "ynë", "yne", "tonë", "tone",
    "botojnë", "botojne", "burim", "burime", "media", "mediat",
    "nxis", "nxisin", "portalet", "shkruan", "shkruhet",
}
_STOPWORDS = _ASKING_WORDS_EN | _ASKING_WORDS_MK | _ASKING_WORDS_SQ

#: A query term matching more than this share of the permitted articles
#: cannot tell one of them from another. Measured rather than chosen: on
#: the chat eval set the question words that wrecked answers sat at 69%
#: ("го") and 99% ("се") of a client's pool, while every term carrying
#: the subject of a question sat at 15% or below.
UNINFORMATIVE_SHARE = 0.35

#: ...but a share of three documents is not evidence about a word. Below
#: this many matches the word is left alone, so that a handful of
#: documents -- a single story's cluster, a client whose window holds
#: four articles -- cannot have the word that matters declared
#: meaningless because it is in two of the three.
UNINFORMATIVE_MINIMUM = 8


def _expanded_stopwords() -> frozenset[str]:
    forms = set(_STOPWORDS)
    for word in _STOPWORDS:
        for variant in search_variants(word):
            forms.update(_TOKEN_RE.findall(variant))
    return frozenset(forms)


_STOPWORD_FORMS = _expanded_stopwords()


@dataclass(frozen=True)
class RetrievalDocument:
    """A permission-filtered document supplied to the ranker."""

    document_id: int
    title: str
    content: str = ""
    summary: str = ""
    entity_names: tuple[str, ...] = ()
    source_name: str = "Unknown"
    source_id: Optional[int] = None
    published_at: Optional[datetime.datetime] = None
    reliability_score: Optional[float] = None
    language: str = ""
    metadata: dict = field(default_factory=dict, compare=False)


@dataclass(frozen=True)
class RankedDocument:
    document: RetrievalDocument
    score: float
    lexical_score: float
    phrase_score: float
    entity_score: float
    freshness_score: float
    source_quality_score: float
    query_coverage: float
    matched_terms: tuple[str, ...]
    #: How many of the question's own words this document carries.
    matched_word_count: int = 0

    def diagnostics(self) -> dict:
        return {
            "document_id": self.document.document_id,
            "score": round(self.score, 4),
            "lexical_score": round(self.lexical_score, 4),
            "phrase_score": round(self.phrase_score, 4),
            "entity_score": round(self.entity_score, 4),
            "freshness_score": round(self.freshness_score, 4),
            "source_quality_score": round(self.source_quality_score, 4),
            "query_coverage": round(self.query_coverage, 4),
            "matched_terms": list(self.matched_terms),
            "matched_word_count": self.matched_word_count,
        }


@dataclass(frozen=True)
class RetrievalOutcome:
    results: tuple[RankedDocument, ...]
    query_terms: tuple[str, ...]
    considered_count: int
    eligible_count: int
    source_count: int
    abstained: bool
    abstention_reason: str = ""
    #: Words of the question that no permitted article contains at all.
    missing_terms: tuple[str, ...] = ()
    #: True when every word of the question matched most of the scope,
    #: so the ranking rests on nothing the question narrowed.
    did_not_narrow: bool = False
    #: The question's words, when no one article carries all of them.
    #: "Граѓански Фронт" is two ordinary words, both common in this
    #: corpus and never together in it; eight articles matching one or
    #: the other read as coverage of the party.
    unmatched_together: tuple[str, ...] = ()

    def diagnostics(self) -> dict:
        return {
            "engine": "hybrid_bm25f_v1",
            "query_terms": list(self.query_terms),
            "considered_count": self.considered_count,
            "eligible_count": self.eligible_count,
            "returned_count": len(self.results),
            "source_count": self.source_count,
            "abstained": self.abstained,
            "abstention_reason": self.abstention_reason,
            "missing_terms": list(self.missing_terms),
            "unmatched_together": list(self.unmatched_together),
            "did_not_narrow": self.did_not_narrow,
            "top_results": [item.diagnostics() for item in self.results[:5]],
        }


def query_term_groups(value: str) -> tuple[tuple[str, ...], ...]:
    """The question's words, each with its spellings in the other script.

    One group is one word. `search_variants` renders the whole question
    in Cyrillic and in Latin, and a Macedonian article is indexed in
    both, so "Мицкоски" and "mickoski" are one word asked for once --
    not two of the four things a document could match. Counting them
    separately made a document carrying half the question look as though
    it carried all of it.
    """
    variants = [_TOKEN_RE.findall(variant) for variant in search_variants(value)]
    if not variants:
        return ()
    groups: list[tuple[str, ...]] = []
    seen: set[str] = set()
    for position in range(len(variants[0])):
        spellings: list[str] = []
        for tokens in variants:
            if position >= len(tokens):
                continue
            token = tokens[position]
            if len(token) < 2 or token in _STOPWORD_FORMS or token in spellings:
                continue
            spellings.append(token)
        if not spellings or spellings[0] in seen:
            continue
        seen.update(spellings)
        groups.append(tuple(spellings))
    return tuple(groups[:16])


def query_terms(value: str) -> tuple[str, ...]:
    """Return distinct Cyrillic/Latin-aware content terms for retrieval."""
    return tuple(term for group in query_term_groups(value) for term in group)


def rank_documents(
    query: str,
    documents: Iterable[RetrievalDocument],
    *,
    limit: int = 12,
    minimum_score: float = 0.85,
    max_per_source: int = 4,
    now: Optional[datetime.datetime] = None,
) -> RetrievalOutcome:
    """Rank authorized documents and abstain when the evidence is weak.

    BM25F-style lexical evidence is the dominant signal. Exact phrases, known
    entity names, publication freshness, and configured source reliability only
    refine documents that already have a lexical match.
    """
    docs = list(documents)
    groups = query_term_groups(query)
    terms = tuple(term for group in groups for term in group)
    if not terms:
        return RetrievalOutcome(
            results=(), query_terms=(), considered_count=len(docs), eligible_count=0,
            source_count=0, abstained=True,
            abstention_reason="The question did not contain enough searchable terms.",
        )
    if not docs:
        return RetrievalOutcome(
            results=(), query_terms=terms, considered_count=0, eligible_count=0,
            source_count=0, abstained=True,
            abstention_reason="No documents were available inside the permitted scope.",
        )

    prepared = [_prepare_document(document) for document in docs]
    document_frequency = Counter()
    for item in prepared:
        present = set()
        for field_tokens in item["tokens"].values():
            present.update(field_tokens)
        for term in terms:
            if term in present:
                document_frequency[term] += 1

    # A term that most of the permitted articles carry cannot say which
    # one answers the question. The stopword lists above hold the asking
    # words somebody thought of; this holds the rest, and it is the part
    # that does not need maintaining. Without it a question whose only
    # searchable words were "се" and "го" -- present in 99% and 69% of
    # one client's articles -- was answered with whatever those two
    # happened to rank highest, and the client was told the confidence
    # was high.
    total_documents = len(prepared)
    informative_groups = tuple(
        group for group in groups
        if min(document_frequency[term] for term in group) <= max(
            UNINFORMATIVE_MINIMUM, UNINFORMATIVE_SHARE * total_documents
        )
    )
    # ...unless that leaves nothing. A client who watches one subject
    # has a window where every article carries its name, and asking
    # about it must not be refused on the grounds that the name is in
    # all of them. When no word narrows the scope, the question has
    # not narrowed the scope -- which is worth saying, and is not the
    # same as having nothing to show.
    did_not_narrow = not informative_groups and bool(groups)
    if did_not_narrow:
        informative_groups = groups
    informative = frozenset(term for group in informative_groups for term in group)
    # Words of the question that no permitted article carries at all.
    # Not a reason to abstain -- the rest of the question may still be
    # answerable -- but the client has to be told, or the answer reads
    # as coverage of something the product has never seen. "Што
    # пишуваат за земјотресот во Скопје?" was answered with eight
    # articles about Skopje, in a corpus where no article contains the
    # word земјотрес.
    missing = tuple(
        group[0] for group in informative_groups
        if not any(document_frequency[term] for term in group)
    )
    current_time = now or utc_now()
    scored: list[RankedDocument] = []
    for item in prepared:
        document = item["document"]
        field_tokens = item["tokens"]
        matched_terms = tuple(
            term for term in terms
            if any(term in tokens for tokens in field_tokens.values())
        )
        if not matched_terms:
            continue
        # Matching only words that nearly everything matches is not
        # evidence of anything.
        if not any(term in informative for term in matched_terms):
            continue

        lexical = 0.0
        field_weights = {"title": 4.0, "summary": 2.2, "entities": 3.4, "content": 1.0}
        field_b = {"title": 0.25, "summary": 0.55, "entities": 0.2, "content": 0.8}
        averages = item["averages"]
        for term in matched_terms:
            df = document_frequency[term]
            inverse_document_frequency = math.log(
                1 + ((total_documents - df + 0.5) / (df + 0.5))
            )
            for field_name, tokens in field_tokens.items():
                frequency = tokens.count(term)
                if not frequency:
                    continue
                length_norm = 1 - field_b[field_name] + field_b[field_name] * (
                    len(tokens) / max(1.0, averages[field_name])
                )
                lexical += field_weights[field_name] * inverse_document_frequency * (
                    (frequency * 2.2) / (frequency + 1.2 * length_norm)
                )

        # Over the question's words, not over the tokens the query
        # expander produced. "Мицкоски" and "mickoski" are one word
        # asked for once, and counting them separately made a document
        # carrying half the question look as though it carried all of
        # it. Uninformative words are left out of the denominator too:
        # transliterating an English question into Cyrillic adds words
        # no Macedonian article will ever contain.
        matched_groups = sum(
            1 for group in informative_groups
            if any(term in matched_terms for term in group)
        )
        coverage = matched_groups / max(1, len(informative_groups))
        normalized_queries = [normalize_text(variant) for variant in search_variants(query)]
        phrase = 0.0
        if len(terms) >= 2:
            if any(value and value in item["normalized"]["title"] for value in normalized_queries):
                phrase = 3.0
            elif any(value and value in item["normalized"]["body"] for value in normalized_queries):
                phrase = 1.5

        entity = 0.0
        query_forms = set(normalized_queries)
        for entity_name in document.entity_names:
            entity_forms = set(search_variants(entity_name))
            if query_forms.intersection(entity_forms):
                entity = max(entity, 3.0)
            elif set(query_terms(entity_name)).intersection(matched_terms):
                entity = max(entity, 1.0)

        freshness = _freshness_score(document.published_at, current_time)
        reliability = _source_quality_score(document.reliability_score)
        score = lexical + phrase + entity + freshness + reliability + (coverage * 1.5)
        if score < minimum_score:
            continue
        scored.append(RankedDocument(
            document=document,
            score=score,
            lexical_score=lexical,
            phrase_score=phrase,
            entity_score=entity,
            freshness_score=freshness,
            source_quality_score=reliability,
            query_coverage=coverage,
            matched_terms=matched_terms,
            matched_word_count=matched_groups,
        ))

    scored.sort(key=lambda item: (
        item.score,
        item.document.published_at or datetime.datetime.min,
        -item.document.document_id,
    ), reverse=True)

    selected: list[RankedDocument] = []
    source_usage: defaultdict[str, int] = defaultdict(int)
    remaining = list(scored)
    while remaining and len(selected) < limit:
        best_index = -1
        best_adjusted = (-1, -1.0)
        for index, candidate in enumerate(remaining):
            source_key = str(candidate.document.source_id or candidate.document.source_name)
            if source_usage[source_key] >= max_per_source:
                continue
            repeat_penalty = 1.0 / (1.0 + 0.22 * source_usage[source_key])
            duplicate_penalty = _story_similarity_penalty(candidate, selected)
            adjusted = candidate.score * repeat_penalty * duplicate_penalty
            # How much of the question a document answers comes before
            # how strongly it answers that much. A question with two
            # words in it -- Мицкоски and буџет -- had eight citations
            # under it of which four carried only the name, because one
            # word repeated in a title outscores two words mentioned
            # once. Spreading across sources and dropping near
            # duplicates are adjustments within one level of answering;
            # they do not promote a document that answers less of the
            # question.
            ranked = (candidate.matched_word_count, adjusted)
            if ranked > best_adjusted:
                best_adjusted = ranked
                best_index = index
        if best_index < 0:
            break
        chosen = remaining.pop(best_index)
        selected.append(chosen)
        source_usage[str(chosen.document.source_id or chosen.document.source_name)] += 1

    source_count = len({
        item.document.source_id or item.document.source_name for item in selected
    })
    # Nothing in the permitted scope carries the whole question. Each
    # word may be ordinary and common -- "граѓански" and "фронт" both
    # are -- and the articles that carry one of them are not coverage
    # of the two together.
    together = (
        tuple(group[0] for group in informative_groups)
        if len(informative_groups) >= 2
        and not any(
            item.matched_word_count >= len(informative_groups) for item in scored
        )
        else ()
    )

    abstained = not selected
    return RetrievalOutcome(
        results=tuple(selected), query_terms=terms, considered_count=len(docs),
        eligible_count=len(scored), source_count=source_count, abstained=abstained,
        abstention_reason=(
            "No permitted document met the minimum relevance threshold."
            if abstained else ""
        ),
        missing_terms=missing,
        unmatched_together=together,
        did_not_narrow=did_not_narrow,
    )


def _prepare_document(document: RetrievalDocument) -> dict:
    normalized = {
        "title": " ".join(search_variants(document.title)),
        "summary": " ".join(search_variants(document.summary)),
        "entities": " ".join(
            variant for name in document.entity_names for variant in search_variants(name)
        ),
        "content": " ".join(search_variants(document.content)),
    }
    tokens = {
        name: _TOKEN_RE.findall(value)
        for name, value in normalized.items()
    }
    return {
        "document": document,
        "normalized": {
            "title": normalize_text(document.title),
            "body": normalize_text(f"{document.summary} {document.content}"),
        },
        "tokens": tokens,
        "averages": {
            "title": 12.0,
            "summary": 60.0,
            "entities": 12.0,
            "content": 500.0,
        },
    }


def _freshness_score(
    published_at: Optional[datetime.datetime],
    now: datetime.datetime,
) -> float:
    if not published_at:
        return 0.0
    reference = now
    observed = published_at
    if observed.tzinfo is not None and reference.tzinfo is None:
        reference = reference.replace(tzinfo=datetime.timezone.utc)
    elif observed.tzinfo is None and reference.tzinfo is not None:
        observed = observed.replace(tzinfo=datetime.timezone.utc)
    age_days = max(0.0, (reference - observed).total_seconds() / 86400)
    return 0.55 * math.exp(-age_days / 120.0)


def _source_quality_score(reliability_score: Optional[float]) -> float:
    if reliability_score is None:
        return 0.0
    bounded = min(1.0, max(0.0, float(reliability_score)))
    return 0.4 * bounded


def _story_similarity_penalty(
    candidate: RankedDocument,
    selected: list[RankedDocument],
) -> float:
    candidate_terms = set(query_terms(candidate.document.title))
    if not candidate_terms:
        return 1.0
    for item in selected:
        existing_terms = set(query_terms(item.document.title))
        union = candidate_terms.union(existing_terms)
        if union and len(candidate_terms.intersection(existing_terms)) / len(union) >= 0.82:
            return 0.72
    return 1.0
