"""One watchlist value, one meaning -- a list of alternatives, any of which counts.

A client who follows a party knows it by several names: the full name,
the abbreviation, and the Latin spelling a diaspora portal uses. The
obvious way to write that down is to put them all in the value, and
every seeded account in this repository did exactly that:

    value="Gragjanski Front GF Gragjanski Front"

Matching AND-ed the words of a value together, which is right for a
phrase -- "javna nabavka" should not match an article that says only
"javna" -- and silently wrong for a list, because no article contains
every alternative at once. The item matched nothing, the dashboard
showed nothing, and nothing anywhere said the watchlist was misread.

Worse, the field did not even mean one thing. Two call sites AND-ed
its words; four others tested the whole value as a literal substring,
so a phrase matched on the dashboard and not in the risk score. The
same row answered the same question two ways.

A value now lists alternatives separated by commas, semicolons, pipes
or newlines, OR-ed -- which is what an Alert has always done with its
`keywords` list -- and each alternative is a phrase whose words must
all appear. A value with no separator is one alternative, so every
value written before this behaves exactly as it did.
"""

import datetime

import pytest

from src.clock import utc_now


@pytest.fixture()
def db(tmp_path):
    from src.models.database import Base, get_engine, get_session_factory

    engine = get_engine(f"sqlite:///{tmp_path / 'watchlist.db'}")
    Base.metadata.create_all(engine)
    session = get_session_factory(engine)()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def account(db):
    """A client and three articles, each naming the party one way."""
    from src.models.database import Client, ClientType, Source, SubscriptionPlan

    client = Client(
        name="Gragjanski Front",
        email="front@example.com",
        client_type=ClientType.POLITICAL_PARTY,
        plan=SubscriptionPlan.PRO,
        country_code="mk",
    )
    source = Source(name="ДЕМО Весник", url="https://demo.example.com", country_code="mk", language="mk")
    db.add_all([client, source])
    db.flush()

    _article(db, source, "full", "Граѓански Фронт го објави програмот")
    _article(db, source, "short", "ГФ бара оставка од министерот")
    _article(db, source, "latin", "Gragjanski Front announced its programme")
    _article(db, source, "other", "Времето утре биде сончево")
    db.commit()
    return client


def _article(db, source, slug, title):
    from src.models.database import Article
    from src.search.normalization import search_blob

    body = f"{title}. " * 12
    db.add(Article(
        source_id=source.id,
        url=f"https://demo.example.com/{slug}",
        title=title,
        content=body,
        search_text=search_blob(title, body),
        language="mk",
        published_at=utc_now() - datetime.timedelta(hours=2),
        content_hash=slug,
        is_processed=True,
        ingestion_method="rss",
    ))


def _watch(db, client, value, label="Граѓански Фронт"):
    from src.models.database import ClientWatchlistItem, WatchlistItemType

    item = ClientWatchlistItem(
        client_id=client.id,
        item_type=WatchlistItemType.KEYWORD,
        label=label,
        value=value,
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    return item


def _titles(rows):
    return sorted(row[0].title if isinstance(row, tuple) else row.title for row in rows)


# --- the reproduction -------------------------------------------------


def test_a_value_listing_alternatives_matches_any_of_them(db, account):
    """The defect, in the shape the seeded accounts were written in."""
    from src.search.client_articles import matching_watchlist_articles

    item = _watch(db, account, "Граѓански Фронт, ГФ, Gragjanski Front")
    found = matching_watchlist_articles(
        db, account, [item], since=utc_now() - datetime.timedelta(days=1)
    )

    assert len(found) == 3, "every spelling of the party is the party"


def test_the_same_value_answers_the_same_for_one_item(db, account):
    """The per-item view and the dashboard list must not disagree."""
    from src.search.client_articles import articles_for_watchlist_item

    item = _watch(db, account, "Граѓански Фронт, ГФ, Gragjanski Front")
    rows = articles_for_watchlist_item(
        db, item, since=utc_now() - datetime.timedelta(days=1)
    )

    assert len(rows) == 3


def test_an_alternative_is_still_a_phrase(db, account):
    """Splitting on commas must not loosen a value into loose words."""
    from src.search.client_articles import matching_watchlist_articles

    item = _watch(db, account, "Граѓански Фронт")
    found = matching_watchlist_articles(
        db, account, [item], since=utc_now() - datetime.timedelta(days=1)
    )

    titles = _titles(found)

    # Both spellings of the full name, because a stored blob carries the
    # Latin and Cyrillic forms of every article. Not the weather report,
    # and not the one that says only the abbreviation.
    assert len(titles) == 2, titles
    assert not any("времето" in title.casefold() for title in titles)
    assert not any(title.startswith("ГФ ") for title in titles)


def test_a_value_without_a_separator_is_unchanged(db, account):
    """Every value written before this change is one alternative."""
    from src.search.watchlist_matching import watchlist_terms

    assert watchlist_terms("јавна набавка") == ["јавна набавка"]


# --- the field means one thing everywhere ------------------------------


def test_the_risk_score_counts_what_the_dashboard_lists(db, account):
    """Risk scoring tested the value as one LIKE pattern and the dashboard
    AND-ed its words, so the same row answered the same question twice."""
    from src.processing.risk_scoring import PoliticalRiskScorer
    from src.search.client_articles import matching_watchlist_articles

    item = _watch(db, account, "Граѓански Фронт, ГФ, Gragjanski Front")
    since = utc_now() - datetime.timedelta(days=1)

    listed = matching_watchlist_articles(db, account, [item], since=since)
    counted = PoliticalRiskScorer(db)._article_ids_for_watchlist_item(item, since)

    assert len(counted) == len(listed) == 3
    assert counted == {article.id for article in listed}


def test_the_risk_score_sees_an_inflected_phrase(db, account):
    """Not only lists: a LIKE on the whole phrase missed the form that
    actually gets written."""
    from src.models.database import Source
    from src.processing.risk_scoring import PoliticalRiskScorer

    source = db.query(Source).first()
    _article(db, source, "tender", "Јавната набавка за автопатот е поништена")
    db.commit()

    item = _watch(db, account, "јавна набавка", label="Набавки")
    counted = PoliticalRiskScorer(db)._article_ids_for_watchlist_item(
        item, utc_now() - datetime.timedelta(days=1)
    )

    assert len(counted) == 1


def test_the_digest_names_the_thing_you_follow(db, account):
    """The one sentence in the digest whose job is to be specific."""
    from src.intelligence.digest import _followed_terms, _why_you_see_this
    from src.models.database import Article

    item = _watch(db, account, "Граѓански Фронт, ГФ, Gragjanski Front")
    article = db.query(Article).filter(Article.title.like("ГФ %")).one()

    line = _why_you_see_this(article, [], _followed_terms([item]))

    assert line == "You follow ГФ."


def test_the_readiness_overview_does_not_call_a_watched_account_thin(db, account):
    """It counts matched articles to decide whether to tell the operator
    to broaden the watchlist."""
    from src.api.main import _readiness_article_matches
    from src.models.database import Article

    item = _watch(db, account, "Граѓански Фронт, ГФ, Gragjanski Front")
    matched = [
        article for article in db.query(Article).all()
        if _readiness_article_matches(article, [item], set())
    ]

    assert len(matched) == 3


# --- what a value is --------------------------------------------------


def test_every_separator_people_actually_type(db):
    from src.search.watchlist_matching import watchlist_terms

    assert watchlist_terms("a, b; c | d\ne/f") == ["a", "b", "c", "d", "e", "f"]
    assert watchlist_terms("  Граѓански   Фронт  ") == ["Граѓански Фронт"]
    assert watchlist_terms("ГФ, гф, ГФ") == ["ГФ"], "one alternative, however often written"
    assert watchlist_terms("", None, ",,,") == []


def test_a_row_written_past_the_api_is_truncated_rather_than_half_expanded(db):
    """The endpoint refuses an over-long value, but a row written straight
    into the database can still hold one, and the expansion below would
    drop its last alternatives inside a query instead."""
    from src.search.watchlist_matching import MAX_ALTERNATIVES, watchlist_terms

    terms = watchlist_terms(", ".join(f"Име{i}" for i in range(1, MAX_ALTERNATIVES + 5)))

    assert len(terms) == MAX_ALTERNATIVES


def test_a_term_needs_all_of_its_words(db):
    from src.search.watchlist_matching import matched_term

    assert matched_term("Јавната набавка е поништена", ["јавна набавка"]) == "јавна набавка"
    assert matched_term("Јавната расправа почна", ["јавна набавка"]) is None
    assert matched_term("", ["јавна набавка"]) is None


def test_the_attack_timeline_can_find_its_own_target(db, account):
    """`analyze_attack_text` looks for the target in a sentence. Handed a
    comma-separated list of names as one form, it found none, so nothing
    a keyword item followed was ever reported as an attack."""
    from src.api.main import _attack_detail_for_article
    from src.models.database import Article

    item = _watch(db, account, "Граѓански Фронт, ГФ, Gragjanski Front", label="")
    article = db.query(Article).filter(Article.title.like("ГФ %")).one()

    detail = _attack_detail_for_article(item, article)

    # Found because the sentence says "ГФ", reported under the first name
    # the client wrote -- not under the whole comma-separated string, which
    # is what the headline used to be built from.
    assert detail["target"] == "Граѓански Фронт"


def test_the_risk_text_match_reads_a_list_of_names(db, account):
    """Counts `watchlist_articles` inside the risk score."""
    from src.processing.risk_scoring import PoliticalRiskScorer

    item = _watch(db, account, "Граѓански Фронт, ГФ, Gragjanski Front")

    assert PoliticalRiskScorer._matches_watchlist_text("гф бара оставка", [item])
    assert not PoliticalRiskScorer._matches_watchlist_text("времето утре", [item])


def test_the_digest_reads_an_inflected_phrase_like_the_rest_of_the_app(db, account):
    """Splitting a list was only half of it. The digest still tested each
    name as a literal string, so a reader following "јавна набавка" was
    told the generic line about an article headlined "Јавната набавка"."""
    from src.intelligence.digest import _followed_terms, _why_you_see_this
    from src.models.database import Article, Source

    source = db.query(Source).first()
    _article(db, source, "tender", "Јавната набавка за автопатот е поништена")
    db.commit()

    item = _watch(db, account, "јавна набавка", label="Набавки")
    article = db.query(Article).filter(Article.title.like("Јавната%")).one()

    assert _why_you_see_this(article, [], _followed_terms([item])) == "You follow јавна набавка."


# --- a list long enough to be cut is refused, not cut ------------------


def test_a_value_listing_more_names_than_can_be_matched_is_refused(db, account):
    """The expansion downstream keeps 24 variants, so a longer list would
    lose its last alternatives inside a query where nothing says so. The
    refusal names the number the client wrote, not the number kept."""
    from fastapi.testclient import TestClient
    from src.api import main
    from src.models.database import User, UserRole
    from src.search.watchlist_matching import MAX_ALTERNATIVES

    db.add(User(
        email="staff@example.com",
        name="Staff",
        password_hash="x",
        role=UserRole.ADMIN,
    ))
    db.commit()
    staff = db.query(User).filter(User.email == "staff@example.com").one()

    main.app.dependency_overrides[main.get_db] = lambda: db
    # The route takes any authenticated caller now and checks
    # ownership itself -- a client picks their own names
    # (docs/PRODUCT_DIRECTION.md section E) -- so staff reach it
    # through get_current_user like everybody else.
    main.app.dependency_overrides[main.get_current_user] = lambda: staff
    try:
        with TestClient(main.app, raise_server_exceptions=False) as api:
            too_long = ", ".join(f"Име{i}" for i in range(1, MAX_ALTERNATIVES + 5))
            refused = api.post(
                f"/api/v1/clients/{account.id}/watchlist",
                json={"item_type": "keyword", "label": "Too many", "value": too_long},
            )
            accepted = api.post(
                f"/api/v1/clients/{account.id}/watchlist",
                json={
                    "item_type": "keyword",
                    "label": "Граѓански Фронт",
                    "value": "Граѓански Фронт, ГФ, Gragjanski Front",
                },
            )
    finally:
        main.app.dependency_overrides.clear()

    assert refused.status_code == 422, refused.text
    assert str(MAX_ALTERNATIVES + 4) in refused.json()["detail"], refused.text
    assert accepted.status_code == 200, accepted.text
