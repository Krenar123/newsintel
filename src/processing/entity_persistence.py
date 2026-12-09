"""Persistence policy for extracted entities.

Curated lexicon matches are safe for client publication. Model discoveries are
stored for review, but are not exposed to clients until a reviewer approves
them. Trust metadata lives in Entity.metadata_json to avoid a schema migration.
"""

from sqlalchemy.orm import Session

from src.models.database import Entity, EntityStatus, EntityType
from src.search.normalization import search_blob


#: Why this product is willing to print this name.
#:
#: Three values, not two. A model-found person published on a measured
#: precision has not been curated by anyone, and `trust_tier` is the
#: field somebody points at when they ask why a named person appeared
#: in a report about political attacks. Saying a model decided it is
#: the honest answer, and it is what lets a reviewer find these again.
CURATED = "curated"
MODEL_AUTO_PUBLISHED = "model_auto_published"
NEEDS_REVIEW = "candidate_requires_review"


def trust_tier_for(publishable: bool, decision_reasons) -> str:
    """The tier a stored entity carries, from how it came to be published."""
    if not publishable:
        return NEEDS_REVIEW
    if "model_person_auto_published" in set(decision_reasons or ()):
        return MODEL_AUTO_PUBLISHED
    return CURATED


def get_or_create_extracted_entity(session: Session, extracted) -> Entity:
    """Persist an extraction without promoting uncurated model output."""
    entity_type = EntityType(extracted.entity_type)
    entity = (
        session.query(Entity)
        .filter(
            Entity.canonical_name == extracted.canonical_name,
            Entity.entity_type == entity_type,
        )
        .first()
    )

    desired_status = (
        EntityStatus.APPROVED
        if extracted.publishable
        else EntityStatus.NEEDS_REVIEW
    )
    if entity is None:
        entity = Entity(
            name=extracted.name,
            canonical_name=extracted.canonical_name,
            entity_type=entity_type,
            status=desired_status,
        )
        session.add(entity)
        session.flush()
    elif extracted.publishable:
        # Curated configuration is the source of truth, including when a noisy
        # legacy record was hidden before the alias was added to the lexicon.
        entity.name = extracted.name
        entity.status = EntityStatus.APPROVED
    elif entity.status == EntityStatus.AUTO:
        entity.status = EntityStatus.NEEDS_REVIEW

    metadata = dict(entity.metadata_json or {})
    existing_provenance = metadata.get("provenance", [])
    if isinstance(existing_provenance, str):
        existing_provenance = [existing_provenance]
    metadata["provenance"] = sorted(
        {str(value) for value in [*existing_provenance, *extracted.provenance] if value}
    )

    existing_aliases = metadata.get("aliases", [])
    if isinstance(existing_aliases, str):
        existing_aliases = [existing_aliases]
    metadata["aliases"] = sorted(
        {str(value) for value in [*existing_aliases, *extracted.matched_aliases] if value},
        key=str.casefold,
    )
    metadata["matched_aliases"] = list(metadata["aliases"])
    metadata["confidence"] = max(
        float(metadata.get("confidence") or 0.0),
        float(extracted.confidence),
    )
    existing_reasons = metadata.get("decision_reasons", [])
    if isinstance(existing_reasons, str):
        existing_reasons = [existing_reasons]
    metadata["decision_reasons"] = sorted({
        str(value)
        for value in [*existing_reasons, *getattr(extracted, "decision_reasons", [])]
        if value
    })
    metadata["evidence_count"] = max(
        int(metadata.get("evidence_count") or 0),
        int(getattr(extracted, "evidence_count", 1)),
    )
    metadata["trust_tier"] = trust_tier_for(
        extracted.publishable, metadata["decision_reasons"]
    )
    metadata["publishable"] = entity.status == EntityStatus.APPROVED
    entity.metadata_json = metadata
    entity.search_text = search_blob(
        entity.name,
        entity.canonical_name,
        *metadata["aliases"],
    )
    return entity
