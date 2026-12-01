"""One verdict on how a source behaved in one ingestion pass.

This rule existed in three copies -- `scripts/ingest.py`,
`scripts/scheduler.py` and `src/api/main.py` -- and they had already
drifted apart. The same source ingested by the scheduler, by the CLI
and by the admin endpoint could be filed three different ways:

* a source that discovered nothing and fetched nothing was `failing`
  in two of them and `no_links` in the third;
* only two of them took `known_urls`, so the API copy could not tell
  "every link is already stored" from "the scraper is broken", and
  reported the second as `rss_only`.

A health label that depends on which process produced it is not a
health label. There is one rule here now, and the callers pass what
they know.
"""

from __future__ import annotations

# Everything an operator should be able to leave alone.
SETTLED_STATUSES = frozenset({"healthy", "caught_up", "rss_only", "disabled"})


def source_status(
    discovered_urls: int,
    scraped_count: int,
    stats: dict,
    known_urls: int = 0,
) -> str:
    """Classify one source's pass.

    `discovered_urls` is what link discovery found, `known_urls` how
    many of those were already stored, `scraped_count` how many were
    successfully extracted, and `stats` the ingest counters.
    """
    if stats.get("stopped_early"):
        return "caught_up"
    if stats.get("error", 0) and not stats.get("new", 0) and not stats.get("duplicate", 0):
        return "error"
    if discovered_urls == 0 and scraped_count == 0:
        # Nothing to scrape. Whether that is fine depends entirely on
        # whether the feed brought anything.
        return "rss_only" if stats.get("total", 0) else "failing"
    if discovered_urls and known_urls >= discovered_urls and scraped_count == 0:
        return "caught_up"
    if scraped_count == 0 and discovered_urls > known_urls:
        # Found article links, extracted none of them. This is a
        # broken scraper, not a feed-only source, and calling it
        # `rss_only` reads as a choice somebody made -- so an outlet
        # that quietly dropped to RSS teasers looked configured.
        # Measured 1 December 2026: Kurir and Telma each discovered
        # five links, extracted none, and were reported `rss_only`.
        return "scraper_failing"
    if scraped_count == 0:
        return "rss_only" if stats.get("total", 0) else "no_links"
    if stats.get("new", 0) or stats.get("duplicate", 0) or stats.get("duplicate_fuzzy", 0):
        return "healthy"
    return "degraded"
