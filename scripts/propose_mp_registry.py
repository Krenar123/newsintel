#!/usr/bin/env python3
"""Propose entity-registry entries for the sitting MPs.

    python scripts/propose_mp_registry.py              # show what is missing
    python scripts/propose_mp_registry.py --apply      # append them

The registry at `config/entities/north_macedonia.yaml` is hand-curated: its
aliases carry spelling variants a generator would not know, such as
"Hristijan Mickovski" beside "Hristijan Mickoski". So this script only ever
*adds* people who are absent. It never edits an existing entry, never removes
one, and never touches an alias somebody wrote by hand.

An MP who leaves parliament is deliberately not removed. They remain a person
the archive has coverage of, and a registry that forgets them stops matching
their name in last year's stories.
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import yaml

from config import settings
from src.ingestion.assembly_open_data import AssemblyOpenDataFetcher
from src.logging_config import configure_logging

REGISTRY_PATH = Path("config/entities/north_macedonia.yaml")
COUNTRY_FILES = {"mk": "north_macedonia"}


def main() -> int:
    configure_logging(settings.log_level)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--country", default=settings.default_country)
    parser.add_argument(
        "--registry", type=Path, default=settings.base_dir / REGISTRY_PATH
    )
    parser.add_argument(
        "--apply", action="store_true",
        help="Append the missing people. Without it, nothing is written.",
    )
    args = parser.parse_args()

    country_path = (
        settings.base_dir / "config" / "countries"
        / f"{COUNTRY_FILES.get(args.country, args.country)}.yaml"
    )
    country_config = yaml.safe_load(country_path.read_text(encoding="utf-8"))

    registry = yaml.safe_load(args.registry.read_text(encoding="utf-8"))
    entities = registry.get("entities") or []
    known = {
        str(entry.get("name", "")).strip()
        for entry in entities
        if entry.get("name")
    }
    known_aliases = {
        str(alias).strip()
        for entry in entities
        for alias in (entry.get("aliases") or [])
    }

    with AssemblyOpenDataFetcher.from_config(country_config) as portal:
        members = portal.fetch_members()

    print(f"Sitting MPs: {len(members)}")
    print(f"Registry entities: {len(entities)}\n")

    proposals = []
    for member in members:
        if not member.full_name:
            continue
        if member.full_name in known or member.full_name in known_aliases:
            continue
        proposals.append({
            "name": member.full_name,
            "type": "person",
            "aliases": member.registry_aliases(),
            # Not a registry field the matcher reads; it is here so a human
            # reviewing the diff can see who they are being asked to add.
            "_party": member.party,
        })

    if not proposals:
        print("Nothing to add. Every sitting MP is already in the registry.")
        return 0

    print(f"{len(proposals)} sitting MPs are not in the registry:\n")
    for proposal in proposals:
        print(f"  {proposal['name']}  ({proposal['_party'][:46]})")
        print(f"    aliases: {', '.join(proposal['aliases'])}")

    if not args.apply:
        print("\nDry run. Nothing written. Re-run with --apply to append them.")
        print("Review the aliases first: transliteration cannot know that a")
        print("name is also spelled another way in the press.")
        return 0

    for proposal in proposals:
        proposal.pop("_party", None)
    registry["entities"] = entities + proposals
    args.registry.write_text(
        yaml.safe_dump(registry, allow_unicode=True, sort_keys=False, width=100),
        encoding="utf-8",
    )
    print(f"\nAppended {len(proposals)} people to {args.registry}")
    print("Now run: python scripts/validate_entity_registry.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
