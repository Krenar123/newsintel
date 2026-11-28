# -*- coding: utf-8 -*-
"""What an alert says it found, against what it found.

`matched_articles` is a sample: every evaluator caps it at ten and the
email and webhook show five of those. The message carried whichever
number that evaluator happened to have, so one event produced three
numbers that disagreed. On the 26 November corpus:

    entity alert    said "10 new articles mention Христијан Мицкоски"
                    when 116 did
    keyword alert   said "55 articles match keywords", recorded 10,
                    sent 5 links, and said nothing about the other 50
    story spread    said 10 stories when 34 had spread

An alert is a push notification. The number in it is the whole message
for anyone reading on a phone.
"""

import datetime as dt

import pytest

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
from src.processing.alerts import (
    Alert,
    AlertChannel,
    AlertEngine,
    AlertNotification,
    AlertType,
    AlertEvaluation,
    MatchedArticle,
)
from src.search.normalization import search_blob


@pytest.fixture
def session(tmp_path):
    engine = get_engine(f"sqlite:///{tmp_path}/alerts.db")
    create_all_tables(engine)
    return get_session_factory(engine)()


def _corpus(session, count, *, text="оставка и скандал во владата"):
    source = Source(
        name="Portal", url="https://alerts.example", country_code="mk", language="mk",
    )
    session.add(source)
    session.flush()
    start = dt.datetime(2026, 11, 20, 9, 0)
    articles = []
    for index in range(count):
        title = f"Вест {index}: {text}"
        article = Article(
            source_id=source.id, title=title, url=f"https://alerts.example/{index}",
            content=f"{title}. Текст на статијата.",
            search_text=search_blob(title, text), language="mk",
            content_hash=f"alert-{index}", word_count=6,
            # The keyword and category evaluators only look at
            # processed articles, which is the same gate that kept
            # alerts silent while 94% of the corpus sat unread.
            is_processed=True,
            published_at=start + dt.timedelta(minutes=index),
            ingested_at=start + dt.timedelta(minutes=index),
        )
        session.add(article)
        articles.append(article)
    session.flush()
    return articles


def _alert(session, kind, criteria, **kwargs):
    alert = Alert(
        name="Test alert", user_email="owner@example.com", alert_type=kind,
        channel=AlertChannel.IN_APP, criteria=criteria, country_code="mk",
        cooldown_minutes=0, is_active=True, **kwargs,
    )
    session.add(alert)
    session.commit()
    return alert


def _evaluate(session):
    return AlertEngine(session).evaluate_all(since=dt.datetime(2026, 11, 1))


class TestTheNumberInTheAlert:
    def test_an_entity_alert_counts_every_article_not_the_first_ten(self, session):
        """It said ten when there were a hundred and sixteen."""
        articles = _corpus(session, 40)
        entity = Entity(
            name="Некој Политичар", canonical_name="некој политичар",
            entity_type=EntityType.PERSON, status=EntityStatus.APPROVED,
        )
        session.add(entity)
        session.flush()
        for article in articles:
            session.add(EntityMention(
                entity_id=entity.id, article_id=article.id, mention_count=1,
            ))
        _alert(session, AlertType.ENTITY, {"entity_id": entity.id})

        evaluation = _evaluate(session)[0]
        assert evaluation.matched_count == 40
        assert len(evaluation.matched_articles) == 10
        assert "40 new article(s)" in evaluation.message

    def test_a_keyword_alert_records_what_it_counted(self, session):
        _corpus(session, 25)
        _alert(session, AlertType.KEYWORD, {"keywords": ["оставка"]})
        evaluation = _evaluate(session)[0]
        assert evaluation.matched_count == 25
        notification = session.query(AlertNotification).one()
        assert notification.articles_matched == 25
        assert notification.payload["articles_shown"] == 10

    def test_a_category_alert_counts_every_article(self, session):
        from src.models.database import ArticleCategory
        articles = _corpus(session, 18)
        for article in articles:
            session.add(ArticleCategory(
                article_id=article.id, category="politics", confidence=0.9,
                is_primary=True,
            ))
        _alert(session, AlertType.CATEGORY, {"category": "politics"})
        evaluation = _evaluate(session)[0]
        assert evaluation.matched_count == 18
        assert len(evaluation.matched_articles) == 10


class TestSayingTheSampleIsASample:
    @staticmethod
    def _evaluation(total, attached):
        return AlertEvaluation(
            alert_id=1, alert_name="Test", triggered=True,
            total_matched=total,
            matched_articles=[
                MatchedArticle(
                    article_id=index, title=f"T{index}", url="u",
                    source_name="s", published_at=None, match_reason="r",
                )
                for index in range(attached)
            ],
        )

    def test_five_links_under_fifty_five_matches_say_so(self):
        assert self._evaluation(55, 10).sample_note(5) == "showing 5 of 55"

    def test_nothing_is_said_when_the_sample_is_the_whole(self):
        assert self._evaluation(3, 3).sample_note(5) == ""

    def test_the_note_never_claims_more_than_is_attached(self):
        """Asked for five, holding two: the note says two."""
        assert self._evaluation(40, 2).sample_note(5) == "showing 2 of 40"

    def test_an_evaluation_without_a_total_falls_back_to_what_it_holds(self):
        evaluation = self._evaluation(None, 4)
        assert evaluation.matched_count == 4
        assert evaluation.sample_note(5) == ""
