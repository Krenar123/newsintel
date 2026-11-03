#!/usr/bin/env python3
"""Add AI summaries to already-ingested articles, through the Batch API.

Ingestion gives every article a free extractive summary. This replaces
that with a written one for the articles worth the spend, and does it
in batches because a backfill is not waiting on any of them -- which is
half the price for the same model, the same prompt and the same
grounding contract.

It will not spend anything without --apply, and prints what the run
would cost first. An article whose generated summary fails the
grounding contract keeps the extractive one it already has.
"""

import argparse
import datetime
import json
import sys
import time
from pathlib import Path

from sqlalchemy import func, or_, select

sys.path.insert(0, str(Path(__file__).parent.parent))

from config import settings
from src.clock import utc_now
from src.i18n import language_name
from src.intelligence.grounded_ai import GroundedAI
from src.models.database import (
    Article, Source, Summary, SummaryType, get_engine, get_session_factory,
)

# Anthropic accepts far more per batch; this keeps one failed submission
# cheap to retry and the progress output meaningful.
BATCH_SIZE = 500

# Batches finish well inside this; the ceiling stops an unattended run
# from waiting forever on a stuck one.
POLL_SECONDS = 20
MAX_WAIT_MINUTES = 240


def candidates(session, country: str, since, until, limit: int) -> list[Article]:
    """Articles with usable text and no written summary yet."""
    written = (
        select(Summary.article_id)
        .where(Summary.summary_type == SummaryType.ABSTRACTIVE)
    )
    date_column = func.coalesce(
        Article.published_at, Article.fetched_at, Article.ingested_at
    )
    query = (
        session.query(Article)
        .join(Source, Source.id == Article.source_id)
        .filter(Source.country_code == country)
        .filter(or_(Article.quality_status == None,
                    Article.quality_status != "excluded"))
        .filter(Article.content != None, Article.content != "")
        .filter(Article.id.notin_(written))
    )
    if since:
        query = query.filter(date_column >= since)
    if until:
        query = query.filter(date_column < until)
    return query.order_by(date_column.desc()).limit(limit).all()


def to_items(articles: list[Article], language: str) -> list[dict]:
    return [{
        "custom_id": article.id,
        "title": article.title or "",
        "text": article.content or "",
        "output_language": language_name(language or article.language or "mk"),
        "sentence_count": 3,
    } for article in articles]


def estimate(items: list[dict]) -> dict:
    """What the run is about to cost, from the text it will actually send.

    Characters per token is the one guess here, and it is the reason
    to run count_tokens on a sample before trusting a large number.
    """
    chars = sum(
        len(item["text"][: settings.ai_summary_input_chars]) + len(item["title"])
        for item in items
    )
    # Scaffolding: the grounding contract, the task and the JSON wrapper.
    overhead_tokens = 260 * len(items)
    input_tokens = chars / settings.ai_summary_chars_per_token + overhead_tokens
    output_tokens = settings.ai_summary_output_tokens * len(items)
    full = (input_tokens / 1e6 * settings.ai_bulk_input_price
            + output_tokens / 1e6 * settings.ai_bulk_output_price)
    return {
        "articles": len(items),
        "input_tokens": int(input_tokens),
        "output_tokens": int(output_tokens),
        "cost_standard": round(full, 2),
        "cost_batch": round(full / 2, 2),
    }


def run_batch(ai: GroundedAI, session, items: list[dict], wait: bool) -> dict:
    batch_id = ai.submit_summary_batch(items)
    print(f"  submitted {len(items)} as {batch_id}")
    if not wait:
        return {"batch_id": batch_id, "written": 0, "rejected": 0, "pending": len(items)}

    deadline = time.monotonic() + MAX_WAIT_MINUTES * 60
    while True:
        status = ai.batch_status(batch_id)
        if status == "ended":
            break
        if time.monotonic() > deadline:
            print(f"  gave up waiting on {batch_id} (status {status}); "
                  f"collect it later with --collect {batch_id}")
            return {"batch_id": batch_id, "written": 0, "rejected": 0,
                    "pending": len(items)}
        time.sleep(POLL_SECONDS)

    return write_results(ai, session, batch_id, items)


def write_results(ai: GroundedAI, session, batch_id: str, items: list[dict]) -> dict:
    results = ai.collect_summary_batch(batch_id, items)
    written = rejected = 0
    for custom_id, generation in results.items():
        if not generation.accepted:
            rejected += 1
            continue
        article = session.get(Article, int(custom_id))
        if article is None:
            continue
        session.add(Summary(
            article_id=article.id,
            summary_type=SummaryType.ABSTRACTIVE,
            text=generation.payload.get("summary", "").strip(),
            language=article.language,
            sentence_count=3,
        ))
        written += 1
    session.commit()
    return {"batch_id": batch_id, "written": written, "rejected": rejected,
            "pending": 0}


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(
        description="Backfill AI article summaries through the Batch API",
    )
    parser.add_argument("--country", default=settings.default_country)
    parser.add_argument("--since", default="", help="ISO date, e.g. 2020-01-01")
    parser.add_argument("--until", default="", help="ISO date, exclusive")
    parser.add_argument("--limit", type=int, default=1000,
                        help="Most articles to consider in this run")
    parser.add_argument("--language", default="mk",
                        help="Language to write the summaries in")
    parser.add_argument("--apply", action="store_true",
                        help="Actually submit. Without it, only the estimate is printed.")
    parser.add_argument("--no-wait", action="store_true",
                        help="Submit and exit; collect later with --collect")
    parser.add_argument("--collect", default="",
                        help="Collect and store a batch submitted earlier")
    args = parser.parse_args()

    engine = get_engine(settings.database_url)
    session = get_session_factory(engine)()
    try:
        def parse(value):
            return datetime.datetime.fromisoformat(value) if value else None

        articles = candidates(
            session, args.country, parse(args.since), parse(args.until), args.limit,
        )
        items = to_items(articles, args.language)
        if not items:
            print("Nothing to summarize for that window.")
            return 0

        plan = estimate(items)
        print(json.dumps(plan, indent=2))

        if args.collect:
            print(write_results(GroundedAI(), session, args.collect, items))
            return 0

        if not args.apply:
            print("\nEstimate only. Re-run with --apply to submit.")
            print("Characters per token is an assumption; confirm it with "
                  "messages.count_tokens on a sample, which is free.")
            return 0

        ai = GroundedAI()
        if not ai.available:
            print("AI is not configured. Set AI_API_KEY and ENABLE_AI_INTELLIGENCE=true.")
            return 1

        totals = {"written": 0, "rejected": 0, "pending": 0, "batches": []}
        for start in range(0, len(items), BATCH_SIZE):
            chunk = items[start:start + BATCH_SIZE]
            print(f"batch {start // BATCH_SIZE + 1}: {len(chunk)} articles")
            result = run_batch(ai, session, chunk, wait=not args.no_wait)
            totals["batches"].append(result["batch_id"])
            for key in ("written", "rejected", "pending"):
                totals[key] += result[key]
            print(f"  {result}")

        print(json.dumps(totals, indent=2))
        return 0
    finally:
        session.close()


if __name__ == "__main__":
    raise SystemExit(main())
