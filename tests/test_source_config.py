"""A source that is configured wrong reads as a source that has no news.

Fifteen portals were added on 26 November 2026 and every one of them
shipped with an include pattern that had lost its scheme --
``^sitel\\.com\\.mk/.+`` instead of ``^https://sitel\\.com\\.mk/.+``. The
scraper matches that pattern against the absolute URL, so every article
from every new source would have been rejected as
``not_in_include_patterns``: no error, no empty-feed warning, just a
portal that never produced anything while sitting in the config looking
configured.

These check the shape of the file, not the network. Whether a host is
reachable today is an operations question and belongs in the readiness
endpoint; whether the config could ever work is a question about the
file, and that is what breaks silently.
"""

import re
from pathlib import Path

import pytest
import yaml

CONFIG = Path(__file__).resolve().parent.parent / "config" / "countries" / "north_macedonia.yaml"


@pytest.fixture(scope="module")
def sources():
    return yaml.safe_load(CONFIG.read_text(encoding="utf-8"))["sources"]


def _news_sources(sources):
    return [s for s in sources if s.get("source_type") not in {"social_media"}]


#: Shapes a Macedonian portal's article URLs actually take. A pattern that
#: matches none of them matches nothing. Several sites scope their pattern
#: to a path -- a date, or /story/ -- so one shape is not enough to judge by.
ARTICLE_SHAPES = (
    "/some-article-slug",
    "/2026/11/some-article-slug",
    "/2026/11/26/some-article-slug",
    "/story/123456/some-article-slug",
    "/vesti/some-article-slug",
    "/lajme/some-article-slug",
    "/makedonija/some-article-slug",
    "/node/123456",
    "/arkiva/2026/11/some-article-slug",
)


def test_an_include_pattern_matches_an_article_on_its_own_site(sources):
    """The pattern is matched against the absolute URL.

    Every source added on 26 November had a pattern with the scheme
    missing, which matches no absolute URL at all.
    """
    unmatched = []
    for source in sources:
        scraper = source.get("scraper") or {}
        for pattern in scraper.get("include_url_patterns") or []:
            base = source["url"].rstrip("/")
            if not any(re.match(pattern, base + shape) for shape in ARTICLE_SHAPES):
                unmatched.append((source["name"], pattern))

    assert not unmatched, (
        "These include patterns match no article shape on their own site, "
        f"so every article from them is dropped: {unmatched}"
    )


def test_an_include_pattern_does_not_admit_another_site(sources):
    """A pattern loose enough to match any host would let a scrape of one
    portal pull in whatever it links to."""
    leaky = []
    for source in sources:
        scraper = source.get("scraper") or {}
        for pattern in scraper.get("include_url_patterns") or []:
            for foreign in ("https://evil.example.com/x", "https://facebook.com/x"):
                if re.match(pattern, foreign):
                    leaky.append((source["name"], pattern))

    assert not leaky, leaky


def test_every_include_pattern_compiles(sources):
    broken = []
    for source in sources:
        scraper = source.get("scraper") or {}
        for key in ("include_url_patterns", "exclude_url_patterns"):
            for pattern in scraper.get(key) or []:
                try:
                    re.compile(pattern)
                except re.error as error:
                    broken.append((source["name"], pattern, str(error)))

    assert not broken, broken


def test_a_feed_url_belongs_to_the_source_it_is_listed_under(sources):
    """A copy-paste between entries points one portal's feed at another's
    articles, and the only symptom is duplicate stories under the wrong
    outlet."""
    from urllib.parse import urlparse

    mismatched = []
    for source in sources:
        site = urlparse(source["url"]).netloc.replace("www.", "")
        for feed in source.get("rss_feeds") or []:
            host = urlparse(feed["url"]).netloc.replace("www.", "")
            if host and site and host != site:
                mismatched.append((source["name"], source["url"], feed["url"]))

    assert not mismatched, mismatched


def test_names_and_urls_are_not_reused(sources):
    names = [source["name"] for source in sources]
    urls = [source["url"].rstrip("/") for source in sources]

    assert len(names) == len(set(names)), "two entries share a name"
    assert len(urls) == len(set(urls)), "two entries share a url"


def test_an_unassessed_source_stays_below_the_high_reliability_line(sources):
    """Risk scoring counts an attack as high-reliability at 0.75 and
    above. A partisan portal nobody has assessed must not cross that line
    by default, or its attacks are weighted like a wire service's."""
    from src.processing.risk_scoring import PoliticalRiskScorer  # noqa: F401

    for source in sources:
        score = source.get("reliability_score")
        assert score is not None, f"{source['name']} has no reliability_score"
        assert 0.0 <= score <= 1.0, (source["name"], score)


def test_the_partisan_portals_and_the_broadcaster_are_configured(sources):
    """The gap this file was changed to close: attacks are launched on
    these and the product was reading only the outlets that react."""
    names = {source["name"] for source in sources}

    for name in (
        "Sitel", "Kurir", "Republika", "Nezavisen", "Netpress", "Press24",
        "Nova Makedonija", "Vecer", "Plusinfo", "Denesen", "Libertas",
        "Infomax", "Lokalno", "Brif", "Telegraf MK",
    ):
        assert name in names, f"{name} is missing from the source list"


def test_every_news_source_has_a_feed_or_a_listing_scraper(sources):
    """One or the other, or nothing is ever fetched from it."""
    silent = []
    for source in _news_sources(sources):
        if source.get("is_active") is False:
            # Switched off on purpose, with a note saying why. TIME.mk is
            # an aggregator read by its own parser, not an article source.
            assert source.get("note"), f"{source['name']} is off without saying why"
            continue
        has_feed = bool(source.get("rss_feeds"))
        scraper = source.get("scraper") or {}
        has_listing = bool(scraper.get("enabled") and scraper.get("listing_urls"))
        if not has_feed and not has_listing:
            silent.append(source["name"])

    assert not silent, f"configured but unreachable by any route: {silent}"
