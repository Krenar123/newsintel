"""Offices held, stored and asked about.

The import side turns Wikidata `position held` statements into
`entity_roles` rows; the read side answers the two questions the
product could not answer before: what offices has this person held,
and who held office at this institution in a given year.

The rule that runs through both: **an undated statement never answers
a dated question.** Wikidata records that somebody held an office far
more often than when, and treating "he was minister" as "he was
minister in 2021" invents a fact that a client would repeat in public.
`EntityRole.covers_year` is where that lives and every date-bounded
read goes through it.

New names arrive as NEEDS_REVIEW
--------------------------------
A Wikidata person the registry has never heard of is created as an
entity in the review queue, not as an approved one. That is the same
contract the extractors have -- the model proposes, a human disposes --
with a much better source behind it: a reviewer sees a name, an office
and a wikidata.org link, which is a one-second decision rather than a
guess. Importing them as approved would put a volunteer-edited claim
straight into a client's dossier.
"""

from __future__ import annotations

import dataclasses
import datetime
from typing import Any, Iterable, Optional

import structlog
from sqlalchemy.orm import Session

from src.clock import utc_now
from src.ingestion.wikidata_roles import RoleStatement
from src.models.database import (
    Entity,
    EntityRole,
    EntityStatus,
    EntityType,
    RoleSourceKind,
)
from src.processing.entity_registry import canonicalize
from src.search.normalization import search_blob
from src.search.predicates import client_publishable_entity_filter

logger = structlog.get_logger()


@dataclasses.dataclass
class ImportReport:
    """What one import run did, in numbers an operator can act on."""

    statements: int = 0
    dated: int = 0
    roles_created: int = 0
    roles_updated: int = 0
    entities_created: int = 0
    entities_matched: int = 0
    institutions_linked: int = 0

    def as_dict(self) -> dict[str, int]:
        return dataclasses.asdict(self)


def _person_entity(db: Session, statement: RoleStatement, *, create: bool) -> Optional[Entity]:
    canonical = canonicalize(statement.person_name)
    if not canonical:
        return None
    entity = (
        db.query(Entity)
        .filter(Entity.canonical_name == canonical)
        .first()
    )
    if entity or not create:
        return entity
    entity = Entity(
        name=statement.person_name,
        canonical_name=canonical,
        search_text=search_blob(statement.person_name),
        entity_type=EntityType.PERSON,
        # The review queue, not the dossier. A reviewer gets a name, an
        # office and a link, which is the easiest decision in that queue.
        status=EntityStatus.NEEDS_REVIEW,
        description=f"{statement.position_name} (Wikidata)",
        metadata_json={
            "wikidata_qid": statement.person_qid,
            "wikidata_url": statement.person_url,
            "proposed_by": "wikidata_roles",
        },
    )
    db.add(entity)
    db.flush()
    return entity


def _institution_entity(db: Session, position_name: str) -> Optional[Entity]:
    """An approved organisation whose name is inside the office's name.

    Deliberately crude and deliberately one-directional: "Министер за
    образование и наука" contains no institution entity, while a
    position named after the Собрание does. A fuzzy guess here would
    attach a minister to the wrong ministry, which is exactly the kind
    of claim this table exists to make checkable.
    """
    haystack = canonicalize(position_name)
    if not haystack:
        return None
    candidates = (
        db.query(Entity)
        .filter(
            client_publishable_entity_filter(),
            Entity.entity_type == EntityType.ORGANIZATION,
        )
        .all()
    )
    best: Optional[Entity] = None
    for entity in candidates:
        canonical = entity.canonical_name or canonicalize(entity.name)
        if len(canonical) < 5 or canonical not in haystack:
            continue
        if best is None or len(canonical) > len(best.canonical_name or ""):
            best = entity
    return best


def import_statements(
    db: Session,
    statements: Iterable[RoleStatement],
    *,
    create_missing_entities: bool = True,
) -> ImportReport:
    """Write role rows for every statement, updating what is already there.

    Keyed on the Wikidata statement id, so a second run corrects dates
    that were added upstream rather than storing the office twice.
    """
    report = ImportReport()
    for statement in statements:
        report.statements += 1
        if statement.is_dated:
            report.dated += 1

        entity = _person_entity(db, statement, create=create_missing_entities)
        if entity is None:
            continue
        if entity.metadata_json and entity.metadata_json.get("proposed_by") == "wikidata_roles":
            report.entities_created += 1
        else:
            report.entities_matched += 1

        institution = _institution_entity(db, statement.position_name)
        if institution is not None:
            report.institutions_linked += 1

        existing = (
            db.query(EntityRole)
            .filter(
                EntityRole.source_kind == RoleSourceKind.WIKIDATA,
                EntityRole.source_ref == statement.statement_id,
            )
            .first()
        )
        values = {
            "entity_id": entity.id,
            "institution_entity_id": institution.id if institution else None,
            "role": statement.position_name[:300],
            "role_key": canonicalize(statement.position_name)[:300],
            "institution_name": statement.position_name[:300],
            "started_on": _as_datetime(statement.started_on),
            "ended_on": _as_datetime(statement.ended_on),
            "source_kind": RoleSourceKind.WIKIDATA,
            "source_url": statement.person_url,
            "source_ref": statement.statement_id,
        }
        if existing:
            for field, value in values.items():
                setattr(existing, field, value)
            report.roles_updated += 1
        else:
            db.add(EntityRole(**values))
            report.roles_created += 1

    logger.info("wikidata_roles_imported", **report.as_dict())
    return report


def _as_datetime(value: Optional[datetime.date]) -> Optional[datetime.datetime]:
    if value is None:
        return None
    return datetime.datetime(value.year, value.month, value.day)


# ---------------------------------------------------------------------
# Reading
# ---------------------------------------------------------------------

def roles_for_entity(
    db: Session,
    entity_id: int,
    *,
    year: Optional[int] = None,
) -> list[EntityRole]:
    """Offices this person held, most recent first.

    With a year, only rows that can actually answer for that year --
    an undated row is dropped rather than assumed to cover it.
    """
    rows = (
        db.query(EntityRole)
        .filter(EntityRole.entity_id == entity_id)
        .order_by(EntityRole.started_on.desc().nullslast())
        .all()
    )
    if year is None:
        return rows
    return [row for row in rows if row.covers_year(year)]


def held_office_at(
    db: Session,
    *,
    institution_entity_id: Optional[int] = None,
    institution_name: str = "",
    year: Optional[int] = None,
) -> list[EntityRole]:
    """Who held office at an institution, optionally in one year."""
    query = db.query(EntityRole)
    if institution_entity_id is not None:
        query = query.filter(EntityRole.institution_entity_id == institution_entity_id)
    elif institution_name:
        needle = canonicalize(institution_name)
        if not needle:
            return []
        query = query.filter(EntityRole.role_key.contains(needle))
    else:
        return []
    rows = query.order_by(EntityRole.started_on.desc().nullslast()).all()
    if year is None:
        return rows
    return [row for row in rows if row.covers_year(year)]


def office_summary(db: Session, entity_id: int, *, now: Optional[datetime.datetime] = None) -> dict[str, Any]:
    """A sentence about what this person has held, and what is missing.

    The undated count is in the payload rather than left out, because
    "three offices on record, two of them without dates" is a different
    statement from "three offices on record" and only one of them is
    true.
    """
    now = now or utc_now()
    rows = roles_for_entity(db, entity_id)
    dated = [row for row in rows if row.is_dated]
    undated = len(rows) - len(dated)
    current = [
        row for row in dated
        if row.ended_on is None or row.ended_on >= now
    ]
    return {
        "roles_held": len(rows),
        "dated": len(dated),
        "undated": undated,
        "current": [
            {
                "role": row.role,
                "started_on": row.started_on.date().isoformat() if row.started_on else None,
                "source_url": row.source_url,
            }
            for row in current
        ],
        "history": [
            {
                "role": row.role,
                "started_on": row.started_on.date().isoformat() if row.started_on else None,
                "ended_on": row.ended_on.date().isoformat() if row.ended_on else None,
                "source_kind": row.source_kind.value,
                "source_url": row.source_url,
            }
            for row in rows
        ],
        "note": (
            f"{undated} of these carry no dates in the source, so they say "
            "the office was held and not when."
            if undated else ""
        ),
    }
