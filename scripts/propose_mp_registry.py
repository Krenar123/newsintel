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
from src.ingestion.assembly_open_data import (
    AssemblyOpenDataFetcher,
    alias_surface,
    registry_proposals,
)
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

    with AssemblyOpenDataFetcher.from_config(country_config) as portal:
        members = portal.fetch_members()

    print(f"Sitting MPs: {len(members)}")
    print(f"Registry entities: {len(entities)}\n")

    proposals = registry_proposals(members, entities)

    if not proposals:
        print("Nothing to add. Every sitting MP is already in the registry.")
        return 0

    shared = [p for p in proposals if p["_dropped"]]
    print(f"{len(proposals)} sitting MPs are not in the registry:\n")
    for proposal in proposals:
        print(f"  {proposal['name']}  ({proposal['_party'][:46]})")
        shown = [
            alias_surface(alias)
            + (" [only beside the full name]" if isinstance(alias, dict) else "")
            for alias in proposal["aliases"]
        ]
        print(f"    aliases: {', '.join(shown) or '(full name only)'}")
        for candidate, reason in proposal["_dropped"].items():
            print(f"    not offered -- {candidate}: {reason}")

    if shared:
        print(
            f"\n{len(shared)} of them lose an alias entirely. The rest keep "
            "their surname only as a guarded alias: it matches inside a piece "
            "that also names them in full, and stays silent in one that does "
            "not, because a bare surname on its own belongs to whoever in the "
            "country happens to have it."
        )

    if not args.apply:
        print("\nDry run. Nothing written. Re-run with --apply to append them.")
        print("Review the aliases first: transliteration cannot know that a")
        print("name is also spelled another way in the press.")
        return 0

    for proposal in proposals:
        proposal.pop("_party", None)
        proposal.pop("_dropped", None)

    appended = _append_entries(args.registry, proposals, expected_before=len(entities))
    print(f"\nAppended {appended} people to {args.registry}")
    print("Existing entries were not rewritten. Now run:")
    print("  python scripts/validate_entity_registry.py")
    return 0


def _append_entries(path: Path, proposals: list[dict], expected_before: int) -> int:
    """Add entries to the end of the registry without rewriting it.

    Dumping the parsed registry back out would be lossless today -- the file
    was generated that way and round-trips byte for byte. It will not stay
    that way: the first person to hand-edit it, add a comment or reorder
    something would have that work silently reformatted by the next run of
    this script. Appending text leaves every existing byte alone, and the
    diff then shows only the people being added.
    """
    original = path.read_text(encoding="utf-8")
    if not original.endswith("\n"):
        original += "\n"

    block = yaml.safe_dump(
        proposals, allow_unicode=True, sort_keys=False, width=100
    )
    path.write_text(original + block, encoding="utf-8")

    # Re-read rather than trust the concatenation: a list appended to the
    # wrong indentation level still parses, just into the wrong shape.
    reloaded = yaml.safe_load(path.read_text(encoding="utf-8"))
    entities = reloaded.get("entities") or []
    if len(entities) != expected_before + len(proposals):
        path.write_text(original, encoding="utf-8")
        raise SystemExit(
            f"Appending produced {len(entities)} entities, expected "
            f"{expected_before + len(proposals)}. The file has been restored."
        )
    if reloaded.get("country_code") != yaml.safe_load(original).get("country_code"):
        path.write_text(original, encoding="utf-8")
        raise SystemExit("Appending changed the country code. The file has been restored.")
    return len(proposals)


if __name__ == "__main__":
    raise SystemExit(main())
