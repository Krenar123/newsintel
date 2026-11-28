# -*- coding: utf-8 -*-
"""Whether an operator can reach every name the queue says is waiting.

The queue counts its tiers with one query and filled a tier's page from
another: the 800 names with the most mentions, filtered afterwards to
whichever of them fell in the asked-for tier. A name with two outlets
behind it and few mentions was never in that window, and reviewing did
not bring it closer.

Measured on a processed corpus before the fix: an operator who worked
the queue until it served nothing reached 992 of 1,271 corroborated
names and 64 of 147 repeated ones. The other 362 stayed in the number
on the screen with no page that could show them.
"""

import datetime as dt

import pytest

import src.api.main as api
from src.models.database import (
    Article,
    Entity,
    EntityMention,
    EntityStatus,
    EntityType,
    Source,
    create_all_tables,
    get_engine,
    get_session_factory,
)
from src.search.normalization import search_blob


@pytest.fixture
def session(tmp_path):
    engine = get_engine(f"sqlite:///{tmp_path}/queue.db")
    create_all_tables(engine)
    return get_session_factory(engine)()


def _corpus(session, *, outlets=3, articles=40):
    sources = []
    for index in range(outlets):
        source = Source(
            name=f"Portal {index}", url=f"https://queue-{index}.example",
            country_code="mk", language="mk",
        )
        session.add(source)
        sources.append(source)
    session.flush()
    rows = []
    start = dt.datetime(2026, 11, 20, 9, 0)
    for index in range(articles):
        title = f"Вест број {index}"
        article = Article(
            source_id=sources[index % len(sources)].id, title=title,
            url=f"https://queue.example/{index}", content=f"{title} текст.",
            search_text=search_blob(title, title), language="mk",
            content_hash=f"queue-{index}", word_count=5,
            published_at=start + dt.timedelta(hours=index),
        )
        session.add(article)
        rows.append(article)
    session.flush()
    return rows


def _queued_name(session, articles, name, *, mentions):
    """A name waiting for review, seen in the given articles."""
    entity = Entity(
        name=name, canonical_name=name.casefold(), entity_type=EntityType.PERSON,
        status=EntityStatus.NEEDS_REVIEW, total_mentions=mentions,
    )
    session.add(entity)
    session.flush()
    for article in articles:
        session.add(EntityMention(
            entity_id=entity.id, article_id=article.id, mention_count=1,
        ))
    return entity


def _drain(session, tier, *, limit=100, rounds=40):
    """Work a tier the way an operator would, until it serves nothing."""
    served = 0
    for _ in range(rounds):
        page = api.list_entities_for_review(
            status=None, tier=tier, limit=limit, db=session, _=None,
        )
        if not page.candidates:
            break
        served += len(page.candidates)
        for row in page.candidates:
            session.get(Entity, row.id).status = EntityStatus.HIDDEN
        session.commit()
    return served


class TestEveryCountedNameCanBeReached:
    """The queue has to be bigger than the window for the window to show.

    `limit * 8`, at the default limit, is 800 names. A fixture smaller
    than that is served whole either way and proves nothing, which is
    how the first version of these tests passed against the bug.
    """

    @staticmethod
    def _crowded(session):
        """900 loud single-outlet names, and 50 quiet two-outlet ones."""
        articles = _corpus(session)
        for index in range(900):
            _queued_name(session, [articles[0]], f"Гласно име {index}",
                         mentions=1000 + index)
        quiet = [
            _queued_name(session, articles[:2], f"Тивко име {index}", mentions=0)
            for index in range(50)
        ]
        session.commit()
        return quiet

    def test_a_corroborated_name_with_few_mentions_is_still_served(self, session):
        """Two outlets carry it, so the note counts it as corroborated.

        Its mention total is low, so under the old window it sat below
        nine hundred single-outlet names and no amount of reviewing
        brought it closer.
        """
        quiet = self._crowded(session)
        page = api.list_entities_for_review(
            status=None, tier="corroborated", limit=100, db=session, _=None,
        )
        names = {row.name for row in page.candidates}
        assert {entity.name for entity in quiet} <= names

    def test_the_corroborated_tier_can_be_emptied(self, session):
        self._crowded(session)
        counted = api._review_tier_counts(session)["corroborated"]
        assert counted == 50
        assert _drain(session, "corroborated") == counted
        assert api._review_tier_counts(session)["corroborated"] == 0

    def test_the_note_and_the_pages_count_the_same_names(self, session):
        articles = _corpus(session)
        for index in range(60):
            _queued_name(session, articles[: (index % 3) + 1], f"Име {index}",
                         mentions=index)
        session.commit()
        counts = api._review_tier_counts(session)
        assert sum(counts[tier] for tier in ("corroborated", "repeated", "thin")) \
            == counts["total_queued"]
        served = sum(_drain(session, tier) for tier in ("corroborated", "repeated", "thin"))
        assert served == counts["total_queued"]


class TestReviewWorkSurvivesReprocessing:
    """A decision has to outlive the next pipeline run.

    1,478 of this corpus's articles were processed for the first time on
    28 November, which put 6,616 names in the queue. If a reprocess
    reset them, every hour an operator spent in there would be spent
    again the next time somebody ran the pipeline.
    """

    def test_a_hidden_name_stays_hidden(self, session):
        from src.processing.entity_persistence import get_or_create_extracted_entity

        class _Extracted:
            name = "Шумска Патека"
            canonical_name = "шумска патека"
            entity_type = "person"
            publishable = False
            provenance = ["ner_model"]
            matched_aliases: list[str] = []
            confidence = 0.4

        first = get_or_create_extracted_entity(session, _Extracted())
        session.commit()
        first.status = EntityStatus.HIDDEN
        session.commit()

        again = get_or_create_extracted_entity(session, _Extracted())
        session.commit()
        assert again.id == first.id
        assert again.status == EntityStatus.HIDDEN

    def test_an_approved_name_stays_approved(self, session):
        from src.processing.entity_persistence import get_or_create_extracted_entity

        class _Extracted:
            name = "Одобрено Име"
            canonical_name = "одобрено име"
            entity_type = "person"
            publishable = False
            provenance = ["ner_model"]
            matched_aliases: list[str] = []
            confidence = 0.4

        first = get_or_create_extracted_entity(session, _Extracted())
        session.commit()
        first.status = EntityStatus.APPROVED
        session.commit()

        again = get_or_create_extracted_entity(session, _Extracted())
        session.commit()
        assert again.status == EntityStatus.APPROVED
