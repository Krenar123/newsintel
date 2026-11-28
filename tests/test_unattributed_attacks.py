"""An attack we cannot attribute is still an attack.

`analyze_attack_text` is strict on purpose: it names an attacker only
when the target, an explicit attack verb and a named attacker appear in
one sentence. The naming rule is right. What was wrong is what happened
to everything that failed it.

`candidate_attackers` is drawn from entities the client may be shown,
and a name discovered by the NER model is stored `needs_review` until a
reviewer approves it. So a sentence that says, in so many words, that
somebody accused the client of blocking reform produced no attacker, and
`if detail["is_attack"]` dropped the whole finding on the floor. The
client's opposition panel read 0.

Measured on the seeded demo database before this change: 17 article and
watchlist-item pairs had the target and an explicit attack verb in one
sentence, and every one of them was reported as nothing.

The fix does not loosen the naming rule and does not publish an
unreviewed name. It reports the finding the product actually made --
attack language aimed at you, in this sentence, from this outlet, with
the attacker not named -- and says which of the two reasons applies, so
an operator knows whether a name is sitting in the review queue.
"""

import datetime

import pytest

from src.clock import utc_now

ACCUSED = "Елена Трајковска го обвини Граѓански Фронт за блокада на реформите"


@pytest.fixture()
def db(tmp_path):
    from src.models.database import Base, get_engine, get_session_factory

    engine = get_engine(f"sqlite:///{tmp_path / 'attacks.db'}")
    Base.metadata.create_all(engine)
    session = get_session_factory(engine)()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def attacked(db):
    """A client, the article that attacks it, and the attacker's name
    stored but not yet approved for publication."""
    from src.models.database import (
        Article, Client, ClientType, ClientWatchlistItem, Entity, EntityMention,
        EntityStatus, EntityType, Source, SubscriptionPlan, WatchlistItemType,
    )
    from src.search.normalization import search_blob

    client = Client(
        name="Граѓански Фронт",
        email="front@example.com",
        client_type=ClientType.POLITICAL_PARTY,
        plan=SubscriptionPlan.PRO,
        country_code="mk",
    )
    source = Source(
        name="ДЕМО Весник", url="https://demo.example.com",
        country_code="mk", language="mk", reliability_score=0.75,
    )
    db.add_all([client, source])
    db.flush()

    body = f"{ACCUSED}. " * 10
    article = Article(
        source_id=source.id,
        url="https://demo.example.com/accused",
        title=ACCUSED,
        content=body,
        search_text=search_blob(ACCUSED, body),
        language="mk",
        published_at=utc_now() - datetime.timedelta(hours=3),
        content_hash="accused",
        is_processed=True,
        ingestion_method="rss",
    )
    attacker = Entity(
        name="Елена Трајковска",
        canonical_name="елена трајковска",
        entity_type=EntityType.PERSON,
        status=EntityStatus.NEEDS_REVIEW,
        metadata_json={"provenance": ["spacy_ner"], "trust_tier": "candidate_requires_review"},
    )
    db.add_all([article, attacker])
    db.flush()
    db.add(EntityMention(article_id=article.id, entity_id=attacker.id, mention_count=1))

    item = ClientWatchlistItem(
        client_id=client.id,
        item_type=WatchlistItemType.KEYWORD,
        label="Граѓански Фронт",
        value="Граѓански Фронт, ГФ",
        priority=1,
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    db.refresh(article)
    return client, item, article


# --- the reproduction -------------------------------------------------


def test_the_analyzer_says_when_it_found_an_attack_it_cannot_attribute():
    from src.processing.attack_analysis import analyze_attack_text

    detail = analyze_attack_text(
        title=ACCUSED,
        content=ACCUSED,
        target="Граѓански Фронт",
        candidate_attackers=[],
    )

    assert detail["is_attack"] is False, "nobody is named, so nobody is named"
    assert detail["unattributed_attack"] is True
    assert detail["allegation"], "the sentence is the finding"


def test_an_attack_waiting_on_a_reviewer_is_not_reported_as_no_attack(db, attacked):
    from src.api.main import _attack_detail_for_article

    _client, item, article = attacked
    detail = _attack_detail_for_article(item, article)

    assert detail["is_attack"] is False
    assert detail["unattributed_attack"] is True
    assert detail["attribution_blocked_by"] == "awaiting_review"
    assert detail["names_awaiting_review"] == 1


def test_the_reason_separates_a_missing_name_from_an_unapproved_one(db, attacked):
    """An operator can clear one of these and not the other."""
    from src.api.main import _attack_detail_for_article
    from src.models.database import EntityMention

    _client, item, article = attacked
    db.query(EntityMention).delete()
    db.commit()
    db.refresh(article)

    detail = _attack_detail_for_article(item, article)

    assert detail["unattributed_attack"] is True
    assert detail["attribution_blocked_by"] == "no_name_found"
    assert detail["names_awaiting_review"] == 0


def test_the_risk_item_counts_it_and_does_not_fall_quiet(db, attacked):
    from src.api.main import _build_watchlist_risk_items

    _client, item, _article = attacked
    rows = _build_watchlist_risk_items(
        db, [item], utc_now() - datetime.timedelta(days=7),
    )

    assert len(rows) == 1
    row = rows[0]
    assert row["attack_count"] == 0, "still nobody named"
    assert row["unattributed_attack_count"] == 1
    assert row["severity"] != "none", "an attack on the client is not a quiet item"


def test_an_unreviewed_name_is_never_asserted_as_the_attacker(db, attacked):
    """The whole reason the attacker was excluded is that nobody has
    approved the name, and the NER model behind it labels Macedonian
    people as places often enough to make that matter. Reporting the
    finding must not smuggle the name out as a candidate.

    The article's own title and the quoted sentence are its words, not
    ours, and are published already -- those are the only places the
    name may appear.
    """
    from src.api.main import _attack_detail_for_article, _build_watchlist_risk_items

    _client, item, article = attacked
    ARTICLE_TEXT_FIELDS = {"title", "allegation", "latest_title", "quote"}

    def asserted_strings(value, key=None):
        if key in ARTICLE_TEXT_FIELDS:
            return
        if isinstance(value, dict):
            for inner_key, inner in value.items():
                yield from asserted_strings(inner, inner_key)
        elif isinstance(value, (list, tuple)):
            for inner in value:
                yield from asserted_strings(inner, key)
        elif isinstance(value, str):
            yield value

    detail = _attack_detail_for_article(item, article)
    rows = _build_watchlist_risk_items(
        db, [item], utc_now() - datetime.timedelta(days=7),
    )

    assert detail["attacker"] is None
    assert detail["names_awaiting_review"] == 1
    assert isinstance(detail["names_awaiting_review"], int)

    for text in [*asserted_strings(detail), *asserted_strings(rows)]:
        assert "Трајковска" not in text, text
        assert "Trajkovska" not in text, text

    assert rows[0]["names_awaiting_review"] == 1


def test_a_rejected_attack_does_not_return_as_an_unattributed_one(db, attacked):
    """An operator who rejected a finding has answered the question. The
    unattributed path would otherwise hand it back with the name removed."""
    from src.api.main import _apply_attack_review, _attack_detail_for_article
    from src.models.database import AttackReview

    _client, item, article = attacked
    detail = _attack_detail_for_article(item, article)
    assert detail["unattributed_attack"] is True

    review = AttackReview(
        client_id=item.client_id,
        watchlist_item_id=item.id,
        article_id=article.id,
        status="rejected",
    )
    reviewed = _apply_attack_review(detail, review)

    assert reviewed["is_attack"] is False
    assert reviewed["unattributed_attack"] is False
    assert reviewed["attribution_blocked_by"] is None


# --- and the screens that have to show it -----------------------------

from pathlib import Path  # noqa: E402

FRONTEND = Path(__file__).resolve().parent.parent / "frontend" / "src"


def test_the_status_line_reports_an_attack_with_no_named_speaker():
    """The sentence a client read while unattributed attacks sat in the
    database was "No sourced risk reports in the selected window."

    The persona workspaces that carried that panel were deleted on 27
    November; the first thing a client now reads is the status line in
    clientDashboard.tsx, and the finding has to survive the move.

    Asserted on the condition rather than on the string: an earlier
    version of this checked that the wording appeared somewhere in the
    file, which stayed true when the guard around it was replaced by
    `false` and the fact stopped rendering.
    """
    source = (FRONTEND / "clientDashboard.tsx").read_text(encoding="utf-8")

    assert "item.unattributed_attack_count ?? 0" in source, (
        "the count is not read from the risk items, so the fact cannot "
        "be true of anything"
    )
    fact = source[source.index("if (unnamed) {"):]
    fact = fact[:fact.index("if (dailyBrief")]
    # Since the interface was translated the sentence is not in the
    # component; the component names a key and the dictionary holds
    # the sentence. Both halves are checked: that the fact renders at
    # all, and that what it renders still says this. English only --
    # whether the Macedonian says the same thing is a question for a
    # Macedonian speaker, and tests/test_translations.py only checks
    # that there is one.
    assert 't("status.speakerUnknown")' in fact
    # The operator-facing half: a name in the review queue is the one
    # thing standing between the client and an attributed report, and
    # saying so is what turns a gap into something somebody can clear.
    assert 't("status.awaitingReview"' in fact
    assert "names_awaiting_review" in source

    english = (FRONTEND / "i18n.ts").read_text(encoding="utf-8")
    english = english[english.index("const en: Dictionary"):]
    english = english[:english.index("\n};")]
    assert '"status.speakerUnknown": ", speaker not established"' in english
    assert "awaiting review" in english


def test_a_capped_count_is_not_printed_as_a_total():
    """The same defect as the tile that read "Sourced risk reports: 0"
    over a panel listing two findings: a number that is right about its
    own unit and wrong about the question being asked.

    `matched_articles` stops counting at a server-side cap, and the
    dashboard printed the cap. A client with two thousand mentions and
    one with exactly five hundred both read "500".
    """
    source = (FRONTEND / "clientDashboard.tsx").read_text(encoding="utf-8")

    assert "matched_articles_capped" in source, "the cap flag is never read"
    helper = source[source.index("function countLabel("):]
    helper = helper[:helper.index("\n\n")]
    assert "capped ?" in helper and "}+`" in helper, (
        "a capped count has to be shown as a floor, not as a total"
    )
    # And the status line has to use it rather than the raw number.
    line = source[source.index('key: "mentions"'):]
    line = line[:line.index('key: "attacks"')]
    assert "countLabel(matched, capped" in line


def test_the_risk_card_pill_does_not_read_zero_over_an_attack():
    """Same shape as the alerts pill that said "0 active" for a listing
    that had failed: a count that is right about its own unit and wrong
    about the question the reader is asking.

    Asserted on the condition, not on the text. A first version of this
    checked that "unattributed_attack_count" appeared somewhere in the
    file, which stayed true when the guard around the pill was replaced
    by `false` and the pill stopped rendering.
    """
    source = (FRONTEND / "cards.tsx").read_text(encoding="utf-8")

    assert "(item.unattributed_attack_count ?? 0) > 0 ? (" in source
    assert "{item.unattributed_attack_count} unattributed" in source


def test_the_timeline_does_not_call_an_attack_a_mention():
    """Also asserted on the condition: the label survived a mutation
    that made it unreachable."""
    source = (FRONTEND / "App.tsx").read_text(encoding="utf-8")

    assert ": event.unattributed_attack" in source
    assert '? "attack, speaker unknown"' in source
    assert 'event.attack_language || event.unattributed_attack ? "coral"' in source


def test_the_other_risk_builder_reports_it_too(db, attacked):
    """`_risk_item_from_article_rows` builds the same shape for the
    response pack and the attack timeline, and had its own copy of the
    `if detail["is_attack"]` filter."""
    from src.api.main import _risk_item_from_article_rows
    from src.search.client_articles import articles_for_watchlist_item

    _client, item, _article = attacked
    rows = articles_for_watchlist_item(
        db, item, since=utc_now() - datetime.timedelta(days=7)
    )
    built = _risk_item_from_article_rows(db, item, rows)

    assert built["attack_count"] == 0
    assert built["unattributed_attack_count"] == 1
    assert built["names_awaiting_review"] == 1
    assert built["severity"] != "none"


def test_a_loud_item_with_an_unattributed_attack_is_not_capped_as_merely_loud():
    """"Loud is not the same as bad" caps an item at medium when nothing
    negative was detected -- and an unattributed attack is something
    negative detected. The cap, not the score, is what changes: an item
    with no such finding is unaffected."""
    from src.api.main import _risk_severity

    loud = dict(
        article_count=30, source_count=8, negative_count=0,
        attack_count=0, priority=1, item_type="keyword",
    )

    assert _risk_severity(**loud) == "medium", "coverage alone is still only coverage"
    assert _risk_severity(**loud, unattributed_attack_count=2) == "critical"


def test_a_quiet_item_with_one_unattributed_attack_is_at_least_low():
    from src.api.main import _risk_severity

    quiet = dict(
        article_count=1, source_count=1, negative_count=0,
        attack_count=0, priority=3, item_type="keyword",
    )

    assert _risk_severity(**quiet) == "none"
    assert _risk_severity(**quiet, unattributed_attack_count=1) == "low"


# --- and why there was nobody to name in the first place --------------


def test_readiness_says_when_there_is_no_model_to_find_anyone_with():
    """Neither spaCy model was installed in this checkout, and nothing
    anywhere said so. Extraction falls back to the curated registry,
    which it logs once per article and reports on no surface: coverage
    of anyone outside the 192 curated names stops, no attacker is ever
    proposed, and the review queue never fills, so even the "awaiting
    review" answer above becomes unavailable."""
    from src.processing.entities import EntityExtractor, ner_model_report

    report = ner_model_report()

    assert set(EntityExtractor.SPACY_MODELS) == {"en_core_web_sm", "xx_ent_wiki_sm"}
    assert report["ok"] is ("xx_ent_wiki_sm" not in report["missing"])
    if report["missing"]:
        assert "spacy download" in report["detail"], "say how to fix it"


def test_a_missing_model_is_reported_without_failing_readiness(monkeypatch, tmp_path):
    """A restart does not install a model, so a 503 would only take a
    working API offline."""
    from fastapi.testclient import TestClient
    from config import settings
    from src.api import main

    monkeypatch.setattr(main, "ner_model_report", lambda: {
        "ok": False,
        "installed": [],
        "missing": ["xx_ent_wiki_sm"],
        "detail": "Entity extraction is registry-only; run: python -m spacy download xx_ent_wiki_sm",
    })
    monkeypatch.setattr(settings, "database_url", f"sqlite:///{tmp_path / 'ready.db'}")

    with TestClient(main.app) as api:
        body = api.get("/health/ready").json()

    check = body["checks"]["entity_extraction"]
    assert check["ok"] is False
    assert check["blocks_readiness"] is False
    assert check["missing_models"] == ["xx_ent_wiki_sm"]
    assert body["status"] == "ready", "the API still serves every request"
