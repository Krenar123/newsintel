#!/usr/bin/env python3
"""Import a Markdown corpus of Macedonian laws into the legal library.

Built for the LawCodex/mk layout -- zakoni/<year>/*.md and ustav/*.md,
YAML front matter, article labels as `#### Член N` -- because that is
the only free corpus with the article structure this product needs.

Two things it refuses to do, both because the corpus cannot support
them honestly.

It does not import amending acts as articles. In an amending act
"Член 1" reads "in the Law on X, article 5 is changed to read...",
which is an instruction to edit a law, not a statement of law.
Retrieved alongside real provisions it would look like one, and a
spokesperson would read it out as though it said something.

It does not pretend an original text is current. The corpus holds
consolidated text for about a hundred laws out of fifteen hundred; for
the rest the original sits alongside separate amending acts with no
link between them. So the importer counts the amending acts whose
title names a law and records that count on every article of it. An
article carrying later amendments is text as first enacted, and the
product says so rather than quoting it as the law today.

Everything lands as needs_review. Nothing here has been checked
against the Official Gazette, and counsel signs off article by
article.

Usage:
    python scripts/import_legal_corpus.py /path/to/LawCodex-mk
    python scripts/import_legal_corpus.py /path/to/corpus --limit 50 --dry-run
"""

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from config import settings
from src.models.database import (
    LegalArticle,
    LegalDocument,
    LegalSourceStatus,
    create_all_tables,
    get_engine,
    get_session_factory,
)
from src.search.normalization import search_blob

# Only these are statements of law.
CITABLE_VERSIONS = {"original", "consolidated"}

ARTICLE_HEADING = re.compile(r"^####\s*Член\s+(\S+)\s*$", re.MULTILINE)

# An amending act is titled "Закон за изменување и дополнување на
# Законот за X"; the law it touches is whatever follows the last
# " на Закон(от) за ". Matched that way round because the preamble
# varies -- изменување, дополнување, or both -- and a pattern over the
# variations kept failing on the ones that combine them.
AMENDING_PREFIX = re.compile(r"^Закон\s+за\s+(?:измен|допoлн|дополн|измена)", re.IGNORECASE)
AMENDS_TITLE = re.compile(r"\bна\s+(Закон(?:от)?\s+за\s+.+)$", re.IGNORECASE)


def _as_date(value: str | None):
    import datetime

    if not value:
        return None
    try:
        return datetime.datetime.fromisoformat(value)
    except ValueError:
        return None


def parse_front_matter(text: str) -> tuple[dict, str]:
    """Split YAML-ish front matter from the body.

    Hand-parsed rather than pulled through a YAML library: the fields
    are flat strings and dates, and adding a dependency for that is
    not worth it.
    """
    if not text.startswith("---"):
        return {}, text
    end = text.find("\n---", 3)
    if end == -1:
        return {}, text
    block, body = text[3:end], text[end + 4 :]
    meta = {}
    for line in block.splitlines():
        if ":" not in line:
            continue
        key, _, value = line.partition(":")
        meta[key.strip()] = value.strip().strip('"').strip("'")
    return meta, body


def parse_articles(body: str) -> list[tuple[str, str]]:
    """(article number, text) for each `#### Член N` section."""
    matches = list(ARTICLE_HEADING.finditer(body))
    articles = []
    for index, match in enumerate(matches):
        start = match.end()
        end = matches[index + 1].start() if index + 1 < len(matches) else len(body)
        text = body[start:end].strip()
        if text:
            articles.append((match.group(1).strip(), text))
    return articles


def normalise_law_title(title: str) -> str:
    """A title in the form amending acts refer to it by."""
    cleaned = re.sub(r"\s+", " ", title or "").strip().lower()
    # Amending acts name the law in the definite accusative: "Законот
    # за X" against a base title of "Закон за X".
    return cleaned.replace("законот за", "закон за")


def amended_law_title(title: str) -> str | None:
    """The law an amending act names, if its title names one."""
    cleaned = (title or "").strip()
    if not AMENDING_PREFIX.match(cleaned):
        return None
    match = AMENDS_TITLE.search(cleaned)
    if not match:
        return None
    return normalise_law_title(match.group(1))


def load_corpus(root: Path, limit: int | None = None) -> list[dict]:
    """Every Markdown file, with its front matter and articles."""
    paths = sorted(root.rglob("*.md"))
    records = []
    for path in paths:
        if path.name.lower() == "readme.md":
            continue
        meta, body = parse_front_matter(path.read_text(encoding="utf-8"))
        if not meta.get("title"):
            continue
        records.append({
            "path": path,
            "meta": meta,
            "articles": parse_articles(body),
        })
        if limit and len(records) >= limit:
            break
    return records


def amendment_dates(records: list[dict]) -> dict[str, list]:
    """When each law was amended, by normalised title.

    Dates rather than a count, because "how many amendments exist" is
    the wrong question for consolidated text. A 2012 consolidation
    already contains everything before it; only the amendments that
    came afterwards leave it out of date, and counting all of them
    made a current text look stale while counting none would have let
    a superseded consolidation pass as current.
    """
    dates: dict[str, list] = {}
    for record in records:
        if record["meta"].get("text_version") != "amendment":
            continue
        target = amended_law_title(record["meta"].get("title", ""))
        if not target:
            continue
        when = _as_date(record["meta"].get("in_force_from")) or _as_date(
            record["meta"].get("date")
        )
        dates.setdefault(target, []).append(when)
    return dates


def amendments_after(dates: list, text_date) -> int:
    """Amendments this text cannot already contain."""
    if not text_date:
        # Without a date for the text, every amendment is a candidate;
        # over-warning is the safe direction.
        return len(dates)
    return sum(1 for when in dates if when and when > text_date)


def import_records(session, records: list[dict], amendments_by_law: dict[str, list]) -> dict:
    """Upsert laws and their articles. Re-running changes nothing."""
    stats = {
        "laws": 0, "articles": 0, "upgraded": 0, "recounted": 0,
        "skipped_amendments": 0, "skipped_empty": 0,
    }

    # Consolidated first. 54 laws appear under one title in both
    # versions, and in path order the older original claimed the
    # article numbers and the consolidated text was skipped as a
    # duplicate -- the wrong text winning, which is the whole failure
    # this feature guards against. The upgrade rule below makes the
    # outcome independent of order; this just avoids the churn.
    records = sorted(
        records,
        key=lambda record: record["meta"].get("text_version") != "consolidated",
    )

    for record in records:
        meta = record["meta"]
        version = meta.get("text_version", "original")
        if version not in CITABLE_VERSIONS:
            stats["skipped_amendments"] += 1
            continue
        if not record["articles"]:
            stats["skipped_empty"] += 1
            continue

        title = meta["title"]
        document = (
            session.query(LegalDocument)
            .filter(LegalDocument.title == title, LegalDocument.country_code == "mk")
            .first()
        )
        if not document:
            document = LegalDocument(
                title=title,
                country_code="mk",
                legal_area=meta.get("type") or "law",
                source_url=meta.get("source"),
                source_name="LDBIS (Ministry of Justice)",
                # Nothing here has been checked against the gazette.
                source_status=LegalSourceStatus.NEEDS_REVIEW,
                language=meta.get("language", "mk"),
                summary=None,
                article_refs=meta.get("identifier"),
            )
            session.add(document)
            session.flush()
            stats["laws"] += 1

        in_force = _as_date(meta.get("in_force_from")) or _as_date(meta.get("date"))
        later = amendments_after(
            amendments_by_law.get(normalise_law_title(title), []), in_force
        )

        for number, text in record["articles"]:
            existing = (
                session.query(LegalArticle)
                .filter(
                    LegalArticle.legal_document_id == document.id,
                    LegalArticle.article_number == number,
                    LegalArticle.language == meta.get("language", "mk"),
                )
                .first()
            )
            if existing:
                # Refresh the amendment count even when the text is
                # unchanged: the rule for computing it can change, and
                # a re-run that cannot correct its own metadata leaves
                # the old answer in place looking authoritative.
                if existing.later_amendments != later:
                    existing.later_amendments = later
                    stats["recounted"] += 1
                # Consolidated text replaces text as first enacted.
                # Never the reverse.
                if version == "consolidated" and existing.text_version != "consolidated":
                    existing.text = text
                    existing.text_version = version
                    existing.in_force_from = in_force or existing.in_force_from
                    existing.official_reference = meta.get("identifier")
                    existing.later_amendments = later
                    existing.search_text = search_blob(text, title)
                    stats["upgraded"] += 1
                continue
            session.add(LegalArticle(
                legal_document_id=document.id,
                article_number=number,
                heading=f"Член {number}",
                text=text,
                language=meta.get("language", "mk"),
                in_force_from=in_force,
                official_reference=meta.get("identifier"),
                source_status=LegalSourceStatus.NEEDS_REVIEW,
                text_version=version,
                later_amendments=later,
                search_text=search_blob(text, title),
            ))
            stats["articles"] += 1
        session.flush()

    return stats


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("corpus", type=Path, help="Root of the Markdown corpus")
    parser.add_argument("--limit", type=int, default=None, help="Only read N files")
    parser.add_argument("--dry-run", action="store_true", help="Report without writing")
    args = parser.parse_args()

    if not args.corpus.exists():
        print(f"Corpus not found: {args.corpus}", file=sys.stderr)
        return 1

    records = load_corpus(args.corpus, args.limit)
    amendments_by_law = amendment_dates(records)
    citable = [r for r in records if r["meta"].get("text_version") in CITABLE_VERSIONS]
    print(
        f"Read {len(records)} file(s): {len(citable)} citable, "
        f"{len(records) - len(citable)} amending acts, "
        f"{len(amendments_by_law)} law(s) with amending acts."
    )
    if args.dry_run:
        consolidated = sum(
            1 for r in citable if r["meta"].get("text_version") == "consolidated"
        )
        print(f"Dry run. Would import {consolidated} consolidated and "
              f"{len(citable) - consolidated} original law(s).")
        return 0

    engine = get_engine(settings.database_url)
    create_all_tables(engine)
    session = get_session_factory(engine)()
    try:
        stats = import_records(session, records, amendments_by_law)
        session.commit()
    finally:
        session.close()

    print(
        f"Imported {stats['articles']} article(s) across {stats['laws']} new law(s), "
        f"upgraded {stats['upgraded']} from original to consolidated text, "
        f"recounted amendments on {stats['recounted']}. "
        f"Skipped {stats['skipped_amendments']} amending act(s) and "
        f"{stats['skipped_empty']} file(s) with no article headings."
    )
    print("All articles are needs_review: nothing here is checked against the gazette.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
