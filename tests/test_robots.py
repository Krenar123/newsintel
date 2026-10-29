"""The scraper obeys robots.txt, and says so when it does not fetch."""

import httpx
import pytest

from src.ingestion.scraper import ROBOTS_USER_AGENT, ArticleScraper, RobotsCache

ARTICLE = "https://telma.example/vesti/article-1"
DISALLOW_ALL = "User-agent: *\nDisallow: /\n"
ALLOW_NEWS = "User-agent: *\nDisallow: /private/\n"


def make_client(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=True)


def responder(robots_status: int, robots_body: str = "", page: str = "<html>ok</html>"):
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        if request.url.path == "/robots.txt":
            return httpx.Response(robots_status, text=robots_body)
        return httpx.Response(200, text=page)

    handler.calls = calls
    return handler


def test_a_disallowed_path_is_not_fetched():
    handler = responder(200, DISALLOW_ALL)
    scraper = ArticleScraper(http_client=make_client(handler), delay_seconds=0)

    assert scraper._fetch_text(ARTICLE) is None
    assert handler.calls == ["https://telma.example/robots.txt"]


def test_an_allowed_path_is_fetched():
    handler = responder(200, ALLOW_NEWS)
    scraper = ArticleScraper(http_client=make_client(handler), delay_seconds=0)

    assert scraper._fetch_text(ARTICLE) == "<html>ok</html>"
    assert ARTICLE in handler.calls


def test_a_disallowed_subtree_blocks_only_that_subtree():
    handler = responder(200, ALLOW_NEWS)
    scraper = ArticleScraper(http_client=make_client(handler), delay_seconds=0)

    assert scraper._fetch_text("https://telma.example/private/x") is None
    assert scraper._fetch_text(ARTICLE) is not None


def test_a_missing_robots_file_allows_everything():
    """A 404 is the ordinary case, not a reason to stop."""
    handler = responder(404)
    scraper = ArticleScraper(http_client=make_client(handler), delay_seconds=0)

    assert scraper._fetch_text(ARTICLE) == "<html>ok</html>"


def test_a_server_error_on_robots_stops_the_fetch():
    """Cannot read the rules, so do not assume permission."""
    handler = responder(503)
    scraper = ArticleScraper(http_client=make_client(handler), delay_seconds=0)

    assert scraper._fetch_text(ARTICLE) is None


def test_an_unreachable_robots_file_stops_the_fetch():
    """Only robots.txt fails here, so the page itself would have loaded."""
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            raise httpx.ConnectError("no route", request=request)
        return httpx.Response(200, text="<html>ok</html>")

    scraper = ArticleScraper(http_client=make_client(handler), delay_seconds=0)

    assert scraper._fetch_text(ARTICLE) is None


def test_robots_is_fetched_once_per_origin():
    handler = responder(200, ALLOW_NEWS)
    scraper = ArticleScraper(http_client=make_client(handler), delay_seconds=0)

    scraper._fetch_text(ARTICLE)
    scraper._fetch_text("https://telma.example/vesti/article-2")

    assert handler.calls.count("https://telma.example/robots.txt") == 1


def test_each_origin_gets_its_own_rules():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            body = DISALLOW_ALL if request.url.host == "blocked.example" else ALLOW_NEWS
            return httpx.Response(200, text=body)
        return httpx.Response(200, text="<html>ok</html>")

    scraper = ArticleScraper(http_client=make_client(handler), delay_seconds=0)

    assert scraper._fetch_text("https://blocked.example/a") is None
    assert scraper._fetch_text("https://open.example/a") is not None


def test_the_override_is_available_but_off_by_default():
    handler = responder(200, DISALLOW_ALL)

    assert ArticleScraper(http_client=make_client(handler)).respect_robots is True

    permitted = ArticleScraper(
        http_client=make_client(handler), delay_seconds=0, respect_robots=False
    )
    assert permitted._fetch_text(ARTICLE) == "<html>ok</html>"


def test_a_crawl_delay_longer_than_ours_is_honoured():
    handler = responder(200, "User-agent: *\nCrawl-delay: 9\n")
    scraper = ArticleScraper(http_client=make_client(handler), delay_seconds=2)

    assert scraper.robots.crawl_delay(ARTICLE) == 9.0


def test_a_crawl_delay_is_none_when_the_site_sets_none():
    handler = responder(200, ALLOW_NEWS)
    scraper = ArticleScraper(http_client=make_client(handler), delay_seconds=2)

    assert scraper.robots.crawl_delay(ARTICLE) is None


def test_the_rate_limiter_takes_the_longer_of_the_two(monkeypatch):
    slept = []
    monkeypatch.setattr("src.ingestion.scraper.time.sleep", slept.append)
    handler = responder(404)
    scraper = ArticleScraper(http_client=make_client(handler), delay_seconds=2)

    scraper._last_request_time = __import__("time").time()
    scraper._rate_limit(9.0)

    assert slept and 8.0 < slept[0] <= 9.0


def test_rules_are_matched_against_our_own_user_agent():
    handler = responder(
        200,
        f"User-agent: {ROBOTS_USER_AGENT}\nDisallow: /vesti/\n\nUser-agent: *\nDisallow:\n",
    )
    scraper = ArticleScraper(http_client=make_client(handler), delay_seconds=0)

    assert scraper._fetch_text(ARTICLE) is None


def test_the_cache_expires(monkeypatch):
    handler = responder(200, ALLOW_NEWS)
    client = make_client(handler)
    cache = RobotsCache(client, ttl_seconds=0)

    cache.allows(ARTICLE)
    cache.allows(ARTICLE)

    assert handler.calls.count("https://telma.example/robots.txt") == 2
