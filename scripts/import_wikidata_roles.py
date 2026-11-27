#!/usr/bin/env python3
"""Import who held which office in North Macedonia, from Wikidata.

    python scripts/import_wikidata_roles.py --dry-run
    python scripts/import_wikidata_roles.py --apply

One SPARQL query per run. The query service is rate-limited and was in
an active outage on 28 November 2026, answering 429 with "one request
per minute"; a run that cannot fetch writes nothing and says so,
because a half-imported office table has gaps that look like facts.

Names the registry does not hold are created as entities in the
**review queue**, never as approved ones. A reviewer sees the name,
the office and a wikidata.org link.
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from config import settings
from src.ingestion.wikidata_roles import WikidataRoleFetcher, WikidataUnavailable
from src.intelligence.offices import import_statements
from src.logging_config import configure_logging
from src.models.database import (
    create_all_tables,
    get_engine,
    get_session_factory,
)


def main() -> int:
    configure_logging(settings.log_level)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="Write the rows.")
    parser.add_argument("--dry-run", action="store_true", help="Fetch and report only.")
    parser.add_argument("--limit", type=int, default=5000)
    parser.add_argument(
        "--no-create-entities", action="store_true",
        help="Only attach offices to names the registry already holds.",
    )
    args = parser.parse_args()
    if not args.apply and not args.dry_run:
        print("Pass --dry-run to look, or --apply to write.", file=sys.stderr)
        return 2

    try:
        statements = WikidataRoleFetcher().fetch(limit=args.limit)
    except WikidataUnavailable as error:
        # Distinct from "there are no offices": one is a fact about
        # North Macedonia and the other is a fact about today.
        print(f"Could not fetch from Wikidata, so nothing was imported.\n  {error}",
              file=sys.stderr)
        return 1

    dated = sum(1 for item in statements if item.is_dated)
    print(f"Fetched {len(statements)} office statement(s); {dated} carry a start date.")
    if not statements:
        print("Nothing to import.")
        return 0

    if args.dry_run:
        for statement in statements[:15]:
            span = (
                f"{statement.started_on or '?'} -> {statement.ended_on or 'present/unknown'}"
                if statement.is_dated else "no dates in the source"
            )
            print(f"  {statement.person_name} | {statement.position_name} | {span}")
        if len(statements) > 15:
            print(f"  ... and {len(statements) - 15} more")
        print("\nDry run. Re-run with --apply to write.")
        return 0

    engine = get_engine(settings.database_url)
    create_all_tables(engine)
    session = get_session_factory(engine)()
    try:
        report = import_statements(
            session, statements,
            create_missing_entities=not args.no_create_entities,
        )
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
        engine.dispose()

    print(
        f"Roles: {report.roles_created} created, {report.roles_updated} updated.\n"
        f"Names: {report.entities_matched} already known, "
        f"{report.entities_created} added to the review queue.\n"
        f"Institutions linked to an approved entity: {report.institutions_linked}."
    )
    if report.statements - report.dated:
        print(
            f"{report.statements - report.dated} statement(s) carry no dates. They are "
            "stored and will not answer a question about a year."
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
