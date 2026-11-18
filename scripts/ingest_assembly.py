#!/usr/bin/env python3
"""Ingest materials put before the Assembly (Собрание).

    python scripts/ingest_assembly.py                      # dry run, last 7 days
    python scripts/ingest_assembly.py --apply
    python scripts/ingest_assembly.py --since 2026-01-01 --max-items 500 --apply

The register entry is taken for every material, because it is small and it is
the citation worth keeping. The material's own document is downloaded only for
materials that match a client watchlist -- see `src/ingestion/assembly_fetcher.py`
for why, and `docs/IDEA_BACKLOG.md` entry 4 for what this source does and does
not cover.

Dry run by default. Nothing is written without --apply.
"""

import argparse
import datetime
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import yaml

from config import settings
from src.clock import utc_now
from src.ingestion.assembly_fetcher import AssemblyFetcher, matching_terms
from src.ingestion.assembly_open_data import AssemblyOpenDataFetcher
from src.logging_config import configure_logging
from src.models.database import (
    Client,
    ClientWatchlistItem,
    create_all_tables,
    get_engine,
    get_session_factory,
)
from src.processing.pipeline import ProcessingPipeline

DEFAULT_LOOKBACK_DAYS = 7

#: The config files are named in full; the product refers to countries by code.
COUNTRY_FILES = {"mk": "north_macedonia"}


def watchlist_terms(session) -> list[str]:
    """Every label and value tracked by an active client.

    Both, because a watchlist item's label is what a human called it and its
    value is what gets matched -- "Energy tender" and "тендер за енергија"
    are routinely different strings, and a parliamentary bill may use either.
    """
    rows = (
        session.query(ClientWatchlistItem.label, ClientWatchlistItem.value)
        .join(Client, Client.id == ClientWatchlistItem.client_id)
        .filter(Client.is_active.is_(True))
        .all()
    )
    terms = []
    for label, value in rows:
        for term in (label, value):
            term = (term or "").strip()
            if term and term not in terms:
                terms.append(term)
    return terms


def _question_articles(country_config: dict, args) -> list:
    """Parliamentary questions, as records we can stand behind.

    The dataset is published whole rather than by date, so this takes the
    file and lets deduplication by question id do the rest -- there is no
    incremental endpoint to ask for only the new ones.
    """
    with AssemblyOpenDataFetcher.from_config(country_config) as portal:
        questions = portal.fetch_questions()
        dated = sum(1 for question in questions if question.sitting_date)
        answered = sum(1 for question in questions if question.was_answered)
        print(
            f"\nParliamentary questions: {len(questions)} "
            f"({dated} carry a sitting date, {answered} are marked answered)"
        )
        print(
            "  The dataset's ShortAnswer field holds no answers, so no answer "
            "text is stored. See src/ingestion/assembly_open_data.py."
        )
        for question in questions[:5]:
            date = f"{question.sitting_date:%Y-%m-%d}" if question.sitting_date else "no date"
            print(f"  {date}  {question.from_mp[:22]:<22} -> {question.addressee[:46]}")
        return [portal.to_raw_article(question) for question in questions]


def main() -> int:
    configure_logging(settings.log_level)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(description="Assembly materials ingestion")
    parser.add_argument(
        "--since",
        default=None,
        help=f"ISO date (YYYY-MM-DD). Default: {DEFAULT_LOOKBACK_DAYS} days ago.",
    )
    parser.add_argument("--max-items", type=int, default=100)
    parser.add_argument(
        "--delay", type=float, default=1.5,
        help="Seconds between requests. Keep it humane; this is a public service.",
    )
    parser.add_argument(
        "--apply", action="store_true",
        help="Write to the database. Without it, nothing is stored.",
    )
    parser.add_argument(
        "--no-documents", action="store_true",
        help="Skip downloading documents even for materials that matched.",
    )
    parser.add_argument("--country", default=settings.default_country)
    parser.add_argument(
        "--questions", action="store_true",
        help="Also ingest parliamentary questions from the open data portal.",
    )
    parser.add_argument(
        "--questions-only", action="store_true",
        help="Skip the materials register and take only the questions.",
    )
    args = parser.parse_args()

    config_path = settings.base_dir / "config" / "countries" / f"{COUNTRY_FILES.get(args.country, args.country)}.yaml"
    country_config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    block = country_config.get("assembly") or {}
    if not block.get("enabled", False):
        print(f"No enabled `assembly:` section in {config_path.name}; nothing to do.")
        return 0

    since = args.since or (
        utc_now().date()
        - datetime.timedelta(days=block.get("lookback_days", DEFAULT_LOOKBACK_DAYS))
    ).isoformat()

    engine = get_engine(settings.database_url)
    create_all_tables(engine)
    session = get_session_factory(engine)()

    try:
        terms = watchlist_terms(session)
        print(f"{'APPLY' if args.apply else 'DRY RUN'}: materials since {since}")
        print(f"Watchlist terms in play: {len(terms)}")

        raw_articles = []
        with AssemblyFetcher.from_config(country_config, delay_seconds=args.delay) as fetcher:
            if args.questions_only:
                materials = []
            else:
                materials = fetcher.fetch_materials(since=since, max_items=args.max_items)
                print(f"Register returned {len(materials)} materials\n")

            matched_count = 0
            for material in materials:
                hits = matching_terms(material, terms)
                flags = []
                if hits:
                    matched_count += 1
                    flags.append("matched: " + ", ".join(hits[:3]))
                if material.is_expedited:
                    flags.append(material.procedure or "expedited")
                if material.eu_compatible:
                    flags.append("EU-aligned")

                if hits and not args.no_documents:
                    fetcher.fetch_detail(material)
                    try:
                        text = fetcher.fetch_full_text(material)
                        if text:
                            flags.append(f"text {len(text)} chars")
                    except Exception as error:  # one bad document is not a failed run
                        flags.append(f"document unreadable: {error}")

                date = (
                    f"{material.registration_date:%Y-%m-%d}"
                    if material.registration_date else "no date"
                )
                suffix = f"  [{'; '.join(flags)}]" if flags else ""
                print(f"  {date}  {material.registration_number:<12} {material.title[:62]}{suffix}")

            print(f"\n{matched_count} of {len(materials)} matched a watchlist term")

            raw_articles = [fetcher.to_raw_article(material) for material in materials]

        if args.questions or args.questions_only:
            raw_articles.extend(_question_articles(country_config, args))

        if not args.apply:
            print("\nDry run. Nothing written. Re-run with --apply to store.")
            return 0

        pipeline = ProcessingPipeline(
            session=session,
            enable_ai=settings.enable_ai_summaries,
            api_key=settings.anthropic_api_key,
            model_path=settings.models_dir,
            languages=["mk", "sq", "en"],
        )
        stats = pipeline.ingest_articles(raw_articles)
        session.commit()
        print(
            f"\nStored: {stats['new']} new, {stats['duplicate']} already held, "
            f"{stats['error']} errors"
        )
        return 0
    finally:
        session.close()


if __name__ == "__main__":
    raise SystemExit(main())
