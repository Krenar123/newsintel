"""Type either script and reach the same coverage.

That is what the product tells users search does, and for two letters of
the Macedonian alphabet it was not true. NFKD decomposes Ѓ and Ќ into
Г and К plus a combining acute, so the accent-stripping written for
Latin diacritics silently turned them into different letters -- in the
query and in the stored text alike. A Latin search for Gjorgji could not
reach a Cyrillic Ѓорѓи article, and ќе, the future-tense particle in a
large share of Macedonian sentences, was stored as ке.

It was invisible from inside Cyrillic: searching Ѓорѓи worked, because
the query was mangled exactly the same way the article had been.
"""

import pytest

from src.search.normalization import (
    cyrillic_to_latin,
    latin_to_cyrillic,
    normalize_text,
    search_blob,
    search_variants,
)


def reaches(query: str, *stored: str) -> bool:
    """Whether a search for `query` finds a document holding `stored`."""
    blob = search_blob(*stored)
    return any(variant in blob for variant in search_variants(query))


@pytest.mark.parametrize("cyrillic,latin", [
    ("Ѓорѓи", "gjorgji"),
    ("Ќе", "kje"),
    ("ѓубре", "gjubre"),
    ("куќа", "kukja"),
])
def test_the_two_accented_looking_letters_survive(cyrillic, latin):
    """Ѓ and Ќ are letters, not accented Г and К."""
    assert cyrillic_to_latin(cyrillic) == latin


@pytest.mark.parametrize("query,stored", [
    ("Gjorgji", "Ѓорѓи Иванов"),
    ("Ѓорѓи", "Gjorgji Ivanov"),
    ("kje", "Ќе има избори"),
    ("Ќе", "Kje ima izbori"),
])
def test_either_script_reaches_the_other(query, stored):
    assert reaches(query, stored)


def test_the_bug_was_invisible_from_inside_cyrillic():
    """Cyrillic-to-Cyrillic kept working while the Latin door was shut,
    which is why nobody saw it."""
    assert reaches("Ѓорѓи", "Ѓорѓи Иванов")


@pytest.mark.parametrize("cyrillic,latin", [
    ("Македонија", "makedonija"),
    ("Скопје", "skopje"),
    ("Мицкоски", "mickoski"),
    ("Чаир", "chair"),
    ("Ѕвезда", "dzvezda"),
    ("Жито", "zhito"),
    ("Њива", "njiva"),
])
def test_the_rest_of_the_alphabet_is_unchanged(cyrillic, latin):
    assert cyrillic_to_latin(cyrillic) == latin


@pytest.mark.parametrize("accented,plain", [
    ("Ѐва", "ева"),
    ("Ѝ", "и"),
])
def test_genuinely_accented_cyrillic_is_still_folded(accented, plain):
    """Ѐ and Ѝ really are accented forms of Е and И, unlike Ѓ and Ќ."""
    assert normalize_text(accented) == plain


def test_albanian_c_cedilla_reaches_the_macedonian_spelling():
    """Ç is the sound Macedonian writes ч. Stripping the cedilla left a
    bare c that reached neither чаир nor Chair."""
    assert normalize_text("Çair") == "chair"
    assert reaches("Çair", "Чаир е општина во Скопје")
    assert reaches("Чаир", "Komuna e Çairit")


@pytest.mark.parametrize("query", ["Çair", "Cair", "Chair", "Чаир"])
def test_every_spelling_of_the_same_place_reaches_it(query):
    """People drop the cedilla constantly. Mapping Ç to "ch" fixed the
    bridge to чаир and broke the bare "Cair" that had worked before, so
    both readings are stored."""
    assert reaches(query, "Чаир и Çair во истиот извештај")


def test_a_cyrillic_query_still_reaches_text_the_old_normalizer_wrote():
    """Until a backfill runs, stored blobs hold the mangled form. The
    plain reading is that same form, so Cyrillic search keeps working
    on un-backfilled rows instead of regressing."""
    old_blob = "горги иванов gorgi ivanov"

    assert any(variant in old_blob for variant in search_variants("Ѓорѓи"))


def test_albanian_xh_is_the_same_sound_as_macedonian_dzh():
    assert latin_to_cyrillic("Xhaferi") == "џафери"
    assert reaches("Xhaferi", "Џафери зборуваше")


def test_albanian_e_with_diaeresis_folds_to_e():
    assert normalize_text("Tetovë") == "tetove"


def test_latin_diacritics_are_still_stripped():
    """The fold still has to do its original job on Latin text."""
    assert normalize_text("Džaferi") == "dzaferi"
    assert normalize_text("Café") == "cafe"


def test_the_blob_carries_both_scripts():
    blob = search_blob("Ѓорѓи Иванов")

    assert "ѓорѓи" in blob
    assert "gjorgji" in blob


def test_punctuation_and_case_still_collapse():
    assert normalize_text("  ЃОРЃИ,   Иванов!  ") == "ѓорѓи иванов"


def test_empty_input_is_not_an_error():
    assert normalize_text(None) == ""
    assert search_variants(None) == []
    assert search_blob(None, "") == ""


class TestStalenessIsVisible:
    """Fixing the normalizer does not fix what it already wrote.

    Every article indexed before the change still carries the mangled
    blob, so search stays broken for them while the code looks correct.
    The report could only see *missing* blobs, which these are not --
    they look indexed.
    """

    @pytest.fixture(scope="class")
    def api(self, tmp_path_factory):
        from fastapi.testclient import TestClient
        from config import settings
        from src.api import main

        url = f"sqlite:///{tmp_path_factory.mktemp('db') / 'search_quality.db'}"
        original = settings.database_url
        settings.database_url = url
        with TestClient(main.app) as client:
            yield client
        settings.database_url = original

    @pytest.fixture(scope="class")
    def staff(self, api):
        from src.api import main
        from src.models.database import User, UserRole

        session = main.SessionFactory()
        try:
            session.add(User(
                email="staff@example.com", name="Staff",
                password_hash=main._hash_password("Str0ng-Passw0rd!"),
                role=UserRole.ADMIN,
            ))
            session.commit()
        finally:
            session.close()
        login = api.post("/api/v1/auth/login", json={
            "email": "staff@example.com", "password": "Str0ng-Passw0rd!",
        })
        assert login.status_code == 200, login.text
        return login.json()["access_token"]

    def _seed(self, blob_for_title):
        """One article, with whatever search blob the caller wants."""
        import datetime as dt

        from src.clock import utc_now
        from src.api import main
        from src.models.database import Article, Source

        session = main.SessionFactory()
        try:
            session.query(Article).delete()
            session.query(Source).delete()
            source = Source(name="Telma", url="https://telma.test", country_code="mk",
                            language="mk", source_type="news", reliability_score=0.8)
            session.add(source)
            session.flush()
            when = utc_now() - dt.timedelta(days=1)
            title = "Ѓорѓи Иванов зборуваше"
            session.add(Article(
                source_id=source.id, url="https://telma.test/a", title=title,
                content=title, search_text=blob_for_title(title),
                published_at=when, fetched_at=when, ingested_at=when,
                content_hash="stale-1", language="mk", ingestion_method="rss",
            ))
            session.commit()
        finally:
            session.close()

    def _report(self, api, staff):
        response = api.get(
            "/api/v1/admin/search/quality?country_code=mk",
            headers={"Authorization": f"Bearer {staff}"},
        )
        assert response.status_code == 200, response.text
        return response.json()

    def test_a_blob_from_the_old_normalizer_is_reported_stale(self, api, staff):
        """The exact blob the broken normalizer produced for this title."""
        self._seed(lambda title: "горги иванов зборуваше gorgi ivanov zboruvashe")
        body = self._report(api, staff)

        assert body["stale_article_search_text"] == 1
        assert body["status"] == "needs_backfill"
        assert any("older normalizer" in line for line in body["recommendations"])

    def test_a_freshly_indexed_row_is_not_reported_stale(self, api, staff):
        from src.search.normalization import search_blob

        self._seed(lambda title: search_blob(title))
        body = self._report(api, staff)

        assert body["stale_article_search_text"] == 0
        assert not any("older normalizer" in line for line in body["recommendations"])

    def test_the_sample_size_is_reported_so_the_count_means_something(self, api, staff):
        from src.search.normalization import search_blob

        self._seed(lambda title: search_blob(title))
        body = self._report(api, staff)

        assert body["sampled_articles"] == 1
        assert "sampled_entities" in body

    def test_a_missing_blob_is_not_double_counted_as_stale(self, api, staff):
        """It is already reported as missing; counting it twice would
        overstate how much a backfill has to repair."""
        self._seed(lambda title: "")
        body = self._report(api, staff)

        assert body["missing_article_search_text"] == 1
        assert body["stale_article_search_text"] == 0
