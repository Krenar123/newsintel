#!/usr/bin/env python3
"""Export a deterministic batch of (article, target) pairs to label for attacks.

The unit is a pair, not an article: the same article is an attack on one
politician and a report about another, and the shipped extractor is asked
the question once per watchlist item.

A pair is selected because the article names a registry entity, never
because `analyze_attack_text` already found something in it. Sampling on
the extractor's own output would measure precision over its hits and
recall over the articles where recall was already non-zero -- the trap
`export_entity_annotation_batch.py` documents for articles, which applies
to pairs the same way.

Two frames are supported and both are declared in the output, so a reader
can tell an estimate of the corpus from an estimate of a slice:

  random   -- uniform over every pair in the corpus.
  lexicon  -- pairs whose target shares a sentence with an attack-language
              stem from `evals/attack_relations/lexicon.yaml`. That file is
              deliberately *not* the extractor's verb list: it is written
              from the language, so a pair it enriches for can still be one
              the extractor misses entirely. Use it to buy positives, and
              weight by `frame_size` when reporting.
"""

import argparse
import hashlib
import json
import random
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from config import settings
from src.models.database import (
    Article,
    Source,
    create_all_tables,
    get_engine,
    get_session_factory,
)
from src.processing.entity_registry import EntityRegistry

LEXICON_PATH = ROOT / "evals" / "attack_relations" / "lexicon.yaml"
SENTENCE_RE = re.compile(r"(?<=[.!?])\s+|\n+")


def _split(record_key: str) -> str:
    bucket = int(hashlib.sha256(record_key.encode("utf-8")).hexdigest()[:8], 16) % 5
    return "holdout" if bucket == 0 else "calibration"


def _registry(country_code: str) -> EntityRegistry:
    return EntityRegistry.load(ROOT / "config" / "entities" / f"{country_code}.yaml")


def _lexicon() -> list[str]:
    if not LEXICON_PATH.exists():
        return []
    data = yaml.safe_load(LEXICON_PATH.read_text(encoding="utf-8")) or {}
    return [str(stem).casefold() for stem in (data.get("stems") or [])]


def _already_exported(path: Path | None) -> set[str]:
    """Record ids a previous batch already holds, labelled or not.

    Labelled or not matters: two batches drawn for the same corpus on
    different frames overlap, and a pair exported twice would be labelled
    twice and counted twice.
    """
    if path is None or not path.exists():
        return set()
    return {
        json.loads(line)["record_id"]
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    }


def _sentences(text: str) -> list[str]:
    return [part.strip() for part in SENTENCE_RE.split(text or "") if part.strip()]


def _near_attack_language(text: str, target_forms: list[str], stems: list[str]) -> bool:
    """A sentence holding both the target and some attack word, any form."""
    for sentence in _sentences(text):
        lowered = sentence.casefold()
        if not any(form.casefold() in lowered for form in target_forms):
            continue
        if any(stem in lowered for stem in stems):
            return True
    return False


def _pairs_for_article(article, source, registry, excerpt_chars: int, stems: list[str]) -> list[dict]:
    text = "\n".join(
        part for part in (article.title, (article.content or "")[:excerpt_chars]) if part
    )
    matches = registry.match(text, language=article.language or "")
    by_entity: dict[str, dict] = {}
    for match in matches:
        if match.entity.entity_type not in ("person", "organization"):
            continue
        slot = by_entity.setdefault(
            match.entity.name,
            {"entity": match.entity, "forms": set()},
        )
        slot["forms"].add(match.text)
    pairs = []
    for name, slot in by_entity.items():
        entity = slot["entity"]
        # What production hands the analyzer as possible attackers: every
        # other registry entity in the piece, under the name the article
        # actually spells it with as well as its canonical one. Canonical
        # names here are Cyrillic, and an Albanian article writes
        # "Filipçe", so a canonical-only list finds nobody in half the
        # country's press.
        canonical = {}
        for other, other_slot in by_entity.items():
            if other == name:
                continue
            for form in {other, *other_slot["forms"]}:
                # Only forms written as a name. „Владата“ matches the
                # Government and „влада“ in „вашата влада“ matches it too;
                # handed that as a candidate the analyzer starts naming a
                # common noun as somebody's accuser.
                if form[:1].isupper() or form.upper() == form:
                    canonical[form] = other
        candidates = sorted(canonical)
        pairs.append({
            "schema_version": 1,
            "record_id": f"article-{article.id}-{entity.canonical_name}",
            "article_id": article.id,
            "title": article.title,
            "text": text,
            "language": article.language,
            "source": source.name if source else None,
            "published_at": article.published_at.isoformat() if article.published_at else None,
            "article_url": article.url,
            "target": entity.name,
            "target_type": entity.entity_type,
            "target_aliases": sorted(
                {rule.value for rule in entity.aliases} | {entity.name} | slot["forms"]
            ),
            "candidate_attackers": candidates,
            #: the form the analyzer may return -> the name a client is shown
            "candidate_canonical": canonical,
            # Recorded on every pair, not only on a lexicon batch: the
            # scorer needs to know which stratum a randomly drawn pair
            # fell into before it can weight the two together.
            "in_lexicon_frame": _near_attack_language(
                text,
                sorted({rule.value for rule in entity.aliases} | {entity.name} | slot["forms"]),
                stems,
            ),
            "annotation": {
                "attack": None,
                "attacker": None,
                "attacker_named_in_text": None,
                "categories": None,
                "evidence": None,
                "reviewer": None,
                "notes": None,
            },
        })
    return pairs


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=120)
    parser.add_argument("--seed", type=int, default=20261128)
    parser.add_argument("--excerpt-chars", type=int, default=1800)
    parser.add_argument("--country", default="north_macedonia")
    parser.add_argument(
        "--frame", choices=("random", "lexicon"), default="random",
        help="random: uniform over every pair. lexicon: only pairs whose "
             "target shares a sentence with an attack-language stem.",
    )
    parser.add_argument(
        "--exclude", type=Path, default=None, metavar="JSONL",
        help="A batch whose pairs to leave out, so two frames drawn over "
             "one corpus do not hand back the same pair twice.",
    )
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument(
        "--counts-only", action="store_true",
        help="Print the frame sizes and write nothing.",
    )
    args = parser.parse_args()

    registry = _registry(args.country)
    stems = _lexicon()
    if args.frame == "lexicon" and not stems:
        raise SystemExit(f"--frame lexicon needs stems in {LEXICON_PATH}")

    engine = get_engine(settings.database_url)
    create_all_tables(engine)
    session = get_session_factory(engine)()
    try:
        rows = (
            session.query(Article, Source)
            .outerjoin(Source, Source.id == Article.source_id)
            .order_by(Article.id)
            .all()
        )
        every_pair: list[dict] = []
        for article, source in rows:
            every_pair.extend(_pairs_for_article(article, source, registry, args.excerpt_chars, stems))
    finally:
        session.close()

    in_frame = [
        pair for pair in every_pair
        if args.frame == "random" or pair["in_lexicon_frame"]
    ]
    print(
        f"articles={len(rows)} pairs={len(every_pair)} "
        f"frame={args.frame} frame_size={len(in_frame)}"
    )
    if args.counts_only:
        return 0

    already = _already_exported(args.exclude)
    available = [pair for pair in in_frame if pair["record_id"] not in already]
    rng = random.Random(args.seed)
    rng.shuffle(available)
    selected = sorted(available[: args.limit], key=lambda pair: pair["record_id"])
    for pair in selected:
        pair["frame"] = args.frame
        pair["frame_size"] = len(in_frame)
        pair["pairs_in_corpus"] = len(every_pair)
        pair["split"] = _split(pair["record_id"])

    destination = args.output or (ROOT / "evals" / "attack_relations" / f"batch_{args.frame}.jsonl")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("w", encoding="utf-8") as handle:
        for pair in selected:
            handle.write(json.dumps(pair, ensure_ascii=False) + "\n")
    print(f"wrote {len(selected)} pairs to {destination}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
