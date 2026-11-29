# -*- coding: utf-8 -*-
"""The brief reaches the client in the language the client reads.

Measured on 29 November 2026 against three accounts -- a Macedonian
figure, an Albanian party and a Macedonian reader -- over a corpus of
ten articles about one watched politician: **26 of 26 server-composed
lines came back in English**, under an interface that had been
translated a day earlier. A Macedonian account's own screen opened

    брифот е готов: Христијан Мицкоски: medium coverage to check before writing

Section D had said the content needed "a prompt and a model, not a
dictionary". That is true of the chat answers, which are generated
prose. It was never true of the brief: its headline, summary,
recommended actions and risk-row advice are fixed templates in
Python, and a template is exactly what a dictionary can translate.

These guards assert the language of what comes back, not its quality.
`tests/test_phrasebook.py` checks the translations are complete and
well-formed. Neither checks they are good; that review is
docs/OWNER_ACTIONS.md section 6f.
"""

import datetime
import re

import pytest
from fastapi.testclient import TestClient

from config import settings
from src import phrasebook
from src.api import main
from src.clock import utc_now
from src.intelligence.digest import build_reader_digest
from src.intelligence.situation import build_brief_summary
from src.models.database import (
    Article,
    Client,
    ClientType,
    ClientWatchlistItem,
    Entity,
    EntityMention,
    EntityStatus,
    EntityType,
    Source,
    SubscriptionPlan,
    User,
    UserRole,
    WatchlistItemType,
)
from src.processing.entity_registry import canonicalize
from src.search.normalization import search_blob

PASSWORD = "Str0ng-Passw0rd!"
SUBJECT = "Христијан Мицкоски"

CYRILLIC = set("абвгдѓежзѕијклљмнњопрстќуфхцчџш")
#: Words that appear in the Albanian strings and in neither other
#: language, so a line can be shown to be Albanian rather than merely
#: not-Macedonian.
ALBANIAN_MARKERS = ("dhe", "për", "nëse", "një", "burime", "lajm", "shqyrto")


def has_cyrillic(text: str) -> bool:
    return any(ch.lower() in CYRILLIC for ch in text)


def looks_albanian(text: str) -> bool:
    low = f" {text.lower()} "
    return any(f" {word} " in low or f" {word}" in low for word in ALBANIAN_MARKERS)


def without_names(text: str) -> str:
    """The sentence with the proper nouns taken out.

    Without this a line is "not English" the moment a Macedonian
    politician is named in it, which is how the first measurement of
    this said 17 of 26 when the true number was 26 of 26.
    """
    cleaned = text
    for name in (SUBJECT, "Мицкоски", "Telma"):
        cleaned = cleaned.replace(name, " ")
    return cleaned


@pytest.fixture(scope="module")
def api(tmp_path_factory):
    url = f"sqlite:///{tmp_path_factory.mktemp('db') / 'language.db'}"
    original = settings.database_url
    settings.database_url = url
    with TestClient(main.app) as client:
        yield client
    settings.database_url = original


@pytest.fixture(scope="module")
def accounts(api):
    """One politician, ten articles, and four accounts reading them."""
    session = main.SessionFactory()
    try:
        source = Source(
            name="Telma", url="https://telma-language.test", country_code="mk",
            language="mk", source_type="news", reliability_score=0.8,
        )
        session.add(source)
        session.flush()
        subject = Entity(
            name=SUBJECT, canonical_name=canonicalize(SUBJECT),
            entity_type=EntityType.PERSON, status=EntityStatus.APPROVED,
            search_text=search_blob(SUBJECT),
        )
        session.add(subject)
        session.flush()
        for index in range(10):
            body = "Мицкоски е обвинет за корупција и притисок врз новинарите. " * 8
            article = Article(
                source_id=source.id,
                url=f"https://telma-language.test/{index}",
                title=f"Напад врз Мицкоски {index}",
                content=body,
                search_text=search_blob(f"Мицкоски напад корупција {index}", body),
                published_at=utc_now() - datetime.timedelta(hours=index * 3),
                content_hash=f"language-{index}",
                language="mk",
            )
            session.add(article)
            session.flush()
            session.add(EntityMention(
                article_id=article.id, entity_id=subject.id, mention_count=4,
            ))

        made = {}
        for key, language, kind in (
            ("mk_figure", "mk", ClientType.POLITICAL_FIGURE),
            ("sq_party", "sq", ClientType.POLITICAL_PARTY),
            ("mk_reader", "mk", ClientType.DIASPORA),
            ("en_figure", "en", ClientType.POLITICAL_FIGURE),
        ):
            record = Client(
                name=f"Account {key}", email=f"{key}@language.test",
                client_type=kind, plan=SubscriptionPlan.PRO,
                country_code="mk", language=language,
                identity_verified_at=datetime.datetime(2026, 11, 1),
            )
            session.add(record)
            session.flush()
            session.add(User(
                email=f"{key}@language.test", name=key,
                password_hash=main._hash_password(PASSWORD),
                role=UserRole.CLIENT, client_id=record.id,
            ))
            session.add(ClientWatchlistItem(
                client_id=record.id, item_type=WatchlistItemType.ENTITY,
                label=SUBJECT, value=SUBJECT, entity_id=subject.id, priority=1,
            ))
            made[key] = record.id
        session.commit()
        return made
    finally:
        session.close()


def read(api, accounts, key):
    """Every composed line one account is shown, as one list."""
    client_id = accounts[key]
    login = api.post("/api/v1/auth/login", json={
        "email": f"{key}@language.test", "password": PASSWORD,
    })
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    brief = api.get(
        f"/api/v1/clients/{client_id}/briefs/daily", headers=headers,
    ).json()
    dashboard = api.get(
        f"/api/v1/clients/{client_id}/dashboard?days=30&refresh=true",
        headers=headers,
    ).json()

    lines = [brief["headline"], brief["summary"]]
    lines += list(brief.get("recommended_actions") or [])
    lines += [
        row["recommended_action"] for row in (brief.get("risk_items") or [])
    ]
    lines += [
        row["recommended_action"] for row in (dashboard.get("risk_items") or [])
    ]
    digest = brief.get("digest")
    if digest:
        lines += [digest["headline"], digest["summary"], digest["note"]]
    return [line for line in lines if line]


def test_a_macedonian_figure_reads_macedonian(api, accounts):
    lines = read(api, accounts, "mk_figure")

    assert lines
    for line in lines:
        assert has_cyrillic(without_names(line)), line


def test_an_albanian_party_reads_albanian(api, accounts):
    lines = read(api, accounts, "sq_party")

    assert lines
    for line in lines:
        cleaned = without_names(line)
        assert looks_albanian(cleaned), line
        assert not has_cyrillic(cleaned), line


def test_a_macedonian_reader_reads_macedonian(api, accounts):
    """The digest is a different composer from the operator brief and
    was translated separately; it gets its own guard."""
    lines = read(api, accounts, "mk_reader")

    assert lines
    for line in lines:
        assert has_cyrillic(without_names(line)), line


def test_an_english_account_still_reads_english(api, accounts):
    """Translating must not take English away from whoever wants it."""
    lines = read(api, accounts, "en_figure")

    assert lines
    for line in lines:
        assert not has_cyrillic(without_names(line)), line
        assert not looks_albanian(without_names(line)), line


def test_the_same_account_in_two_languages_says_the_same_thing(api, accounts):
    """Same corpus, same watchlist, same persona -- so the two briefs
    must differ in language and not in how many things they say."""
    macedonian = read(api, accounts, "mk_figure")
    english = read(api, accounts, "en_figure")

    assert len(macedonian) == len(english)


def test_the_client_type_is_not_printed_at_the_reader(api, accounts):
    """The empty-brief summary used to open "No stored articles matched
    this political_party watchlist" -- an enum value, in English, in a
    sentence about somebody's own account."""
    for key in accounts:
        for line in read(api, accounts, key):
            for value in (item.value for item in ClientType):
                assert value not in line, (key, line)


# -- The composers on their own ---------------------------------------

@pytest.mark.parametrize("language", ["mk", "sq"])
def test_the_summary_composer_takes_a_language(language):
    result = build_brief_summary(
        watchlist_size=3, risk_items=[], article_count=0,
        source_count=0, days=7, language=language,
    )

    assert result["text"] != build_brief_summary(
        watchlist_size=3, risk_items=[], article_count=0,
        source_count=0, days=7,
    )["text"]


def test_a_quoted_allegation_is_not_translated():
    """The frame moves; the quote does not. It is a sentence lifted
    verbatim from an outlet, and putting it into Macedonian would be
    putting words in their mouth."""
    from src.intelligence.situation import _lead

    quote = "corruption in the road tender"
    line = _lead(
        {"allegation": quote, "reported_by": "Telma", "confidence": 0.9},
        "Мицкоски", "mk",
    )

    assert quote in line
    assert "објави" in line, line


def english_fragments(prefixes: tuple[str, ...]) -> list[str]:
    """Literal runs of English the frame would produce, from the book itself.

    Derived rather than typed, so a phrase added later is covered
    without anybody remembering to add it here. Each English template
    is split on its placeholders and the longest literal pieces kept:
    those are the words that would still be English if a language
    never reached the composer.
    """
    fragments = set()
    for key, entry in phrasebook.PHRASES.items():
        if not key.startswith(prefixes):
            continue
        for piece in re.split(r"\{[^}]*\}", entry["en"]):
            piece = piece.strip(" .,:;\"'\u201c\u201d")
            if len(piece) >= 14:
                fragments.add(piece)
    return sorted(fragments)


@pytest.mark.parametrize("key", ["mk_figure", "sq_party", "mk_reader"])
def test_no_english_frame_survives_in_a_translated_brief(api, accounts, key):
    """The guard the Cyrillic check could not be.

    A summary that leads on an attack quotes the article verbatim, and
    the article is in Macedonian -- so "Coverage matched X, with no
    attacker identified confidently enough to name" passed a test
    asking only whether the line contained Cyrillic. This asks the
    opposite question: is any of the English frame still in it.
    """
    fragments = english_fragments(("summary.", "situation.", "digest.", "brief.", "action.", "headline."))
    assert len(fragments) > 40, "the fragment list stopped being derived"

    for line in read(api, accounts, key):
        for fragment in fragments:
            assert fragment not in line, f"English frame in {key}: {fragment!r}"


def test_an_account_with_no_coverage_is_answered_in_its_own_language(api, accounts):
    """The empty-brief sentence is a different branch, and nothing
    reached it: every account in this file has matching articles. It
    is also where the client type used to be printed at the reader."""
    session = main.SessionFactory()
    try:
        record = Client(
            name="Quiet Account", email="quiet@language.test",
            client_type=ClientType.POLITICAL_PARTY, plan=SubscriptionPlan.PRO,
            country_code="mk", language="mk",
            identity_verified_at=datetime.datetime(2026, 11, 1),
        )
        session.add(record)
        session.flush()
        session.add(User(
            email="quiet@language.test", name="Quiet",
            password_hash=main._hash_password(PASSWORD),
            role=UserRole.CLIENT, client_id=record.id,
        ))
        session.add(ClientWatchlistItem(
            client_id=record.id, item_type=WatchlistItemType.KEYWORD,
            label="нешто што никој не го пишува",
            value="нешто што никој не го пишува", priority=1,
        ))
        session.commit()
        client_id = record.id
    finally:
        session.close()

    login = api.post("/api/v1/auth/login", json={
        "email": "quiet@language.test", "password": PASSWORD,
    })
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    brief = api.get(
        f"/api/v1/clients/{client_id}/briefs/daily", headers=headers,
    ).json()

    assert not brief["matched_articles"], "this account is meant to be quiet"
    # Cyrillic is not enough on its own here: the window inside the
    # sentence ("последните 14 дена") is translated separately, so an
    # English frame wrapped around it still contains Cyrillic. The
    # fragments say whether the frame itself moved.
    fragments = english_fragments(("summary.", "situation."))
    for line in [brief["headline"], brief["summary"]]:
        assert has_cyrillic(line), line
        for fragment in fragments:
            assert fragment not in line, f"English frame: {fragment!r}"
        for value in (item.value for item in ClientType):
            assert value not in line, line


def test_resolve_language_is_what_decides_the_fallback():
    """Asserted on its own, because `phrase` has a fallback of its own
    and hid this: with resolve_language returning the unknown code
    unchanged, the brief still came out English and the guard passed."""
    assert phrasebook.resolve_language("de") == "en"
    assert phrasebook.resolve_language(None) == "en"
    assert phrasebook.resolve_language("") == "en"
    assert phrasebook.resolve_language("MK") == "mk"
    assert phrasebook.resolve_language(" sq ") == "sq"


def test_an_unknown_client_language_falls_back_to_english(api, accounts):
    """A client row can hold anything; a brief is better than a 500."""
    session = main.SessionFactory()
    try:
        record = session.get(Client, accounts["mk_figure"])
        original = record.language
        record.language = "de"
        session.commit()
    finally:
        session.close()
    try:
        line = phrasebook.phrase("action.defence.medium", "de")
        assert line == phrasebook.PHRASES["action.defence.medium"]["en"]
    finally:
        session = main.SessionFactory()
        try:
            session.get(Client, accounts["mk_figure"]).language = original
            session.commit()
        finally:
            session.close()


def test_the_digest_window_is_in_the_reader_s_language():
    """`in the last 14 days` sat inside otherwise-translated sentences."""
    for language in ("mk", "sq"):
        window = phrasebook.phrase("digest.window.days", language, days=14)
        assert "in the last" not in window
        assert "14" in window
