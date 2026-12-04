"""Validated, Unicode-aware registry for production entity matching.

The registry is deliberately deterministic. Curated aliases are the only
automatic publication path; statistical NER remains a discovery mechanism.
"""

from __future__ import annotations

import functools
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

import yaml

from config import settings
from src.search.normalization import ALBANIAN_LETTERS


ENTITY_TYPES = {"person", "organization", "location"}

# The states a Macedonian newsroom writes about, in the form an institution
# of theirs is named in: "Владата на Србија", "Собранието на Косово". An
# unqualified "Владата" means this country's government; qualified, it means
# whoever the sentence says. Measured over the legal corpus, 33 mentions of a
# foreign government were being filed as the Macedonian one, and laws hardly
# discuss the neighbours at all.
#
# Kept here rather than spelled out in the registry so the list has one
# home. `foreign_institution_exclusions()` turns it into alias terms.
FOREIGN_STATES = (
    "Србија", "Косово", "Албанија", "Бугарија", "Грција", "Црна Гора",
    "Турција", "Хрватска", "Словенија", "Босна и Херцеговина", "Романија",
    "Унгарија", "Италија", "Германија", "Франција", "Русија", "Украина",
    "Австрија", "Швајцарија", "Велика Британија", "Кина", "САД",
)

# Words that put a document in party politics, as stems so that the endings
# Macedonian and Albanian add do not have to be listed. Deliberately narrow:
# "влада", "министер" and "собрание" are left out because a story about a
# care home called ДОМ can easily carry all three, and a term that does not
# separate the two readings is not a term, it is noise.
#
# This is a requirement, so the way it fails is a mention missed rather than
# a mention invented. That is the direction to fail in.
# Cut short enough to survive the endings: Macedonian builds adjectives off
# these too, and "коалициј" does not appear in "коалициониот договор".
PARTY_CONTEXT = (
    "парти", "коалиц", "пратени", "избор", "опозиц", "владејачк",
    "лидер", "мандат",
    "parti", "koalicion", "deputet", "zgjedhj", "opozit", "lider", "mandat",
)


ELLIPSIS = "..."


def _fit(text: str, limit: int) -> str:
    """`text`, never longer than `limit`, with an ellipsis if cut.

    The ellipsis has to come out of the budget, not be added on top of
    it. This read `text[:limit] + "..."` until 4 December 2026, which
    returns `limit + 3` characters for anything long enough to need
    cutting -- and `limit` here defaults to 500 because that is the
    width of `EntityMention.context_snippet`. So every snippet that
    was trimmed to fit the column was three characters too wide for
    it.

    SQLite does not enforce `VARCHAR` length, so in development the
    503 characters went in and nothing happened. On PostgreSQL the
    insert raises, the session is poisoned, and the whole processing
    batch rolls back: in the first forty minutes of the live
    deployment that left 988 of 1002 articles unprocessed.
    """
    if limit <= 0:
        return ""
    if len(text) <= limit:
        return text
    if limit <= len(ELLIPSIS):
        return text[:limit]
    return text[: limit - len(ELLIPSIS)] + ELLIPSIS


def party_context_terms() -> list[str]:
    """Stems that mean a document is talking about party politics.

    For a party whose name is also an ordinary word -- ДОМ is "home", ГРОМ
    is "thunder", ЗНАМ is "I know" -- capitals are not enough on their own.
    They settle ordinary prose, where the word is lower case, and they settle
    nothing in an all-capitals headline, where every word looks like an
    acronym. What separates the two readings is what the rest of the piece is
    about.
    """
    return list(PARTY_CONTEXT)


# The longer form that turns up beside the short one in formal writing.
# "Владата на Република Србија" is idiomatic; "на Републиката Србија" is not.
_FORMAL_PREFIX = "Република"


def foreign_institution_exclusions() -> list[str]:
    """Phrases that, immediately after an institution, hand it to another state.

    Checked against what directly follows the alias, not against the sentence
    around it. A sentence can name two governments at once -- "Договор меѓу
    Владата на Република Македонија и Владата на Романија" -- and a
    sentence-scoped rule throws away the Macedonian one along with the
    Romanian. Measured over the legal corpus, which is thick with bilateral
    treaties, that cost 323 correct matches to remove 33 wrong ones. What
    directly follows the words is unambiguous.
    """
    terms = []
    for state in FOREIGN_STATES:
        terms.append(f"на {state}")
        terms.append(f"на {_FORMAL_PREFIX} {state}")
    return terms
_WORD_RE = re.compile(r"[^\W_]+", re.UNICODE)

# How much text after a match is read to see who the institution belongs to.
# Long enough for "на Босна и Херцеговина" with room to spare.
_FOLLOWING_WINDOW = 64

def canonicalize(value: str) -> str:
    """Return a stable identity key while preserving non-Latin scripts.

    The Albanian letters fold the way `src.search.normalization` folds
    them, and for the reason its own comment gives: ç is the sound
    Macedonian writes ч and transliterates "ch", so Filipçe and
    Filipche are one name. Without the fold they were two, and the
    registry -- which spells its aliases Filipche -- matched nobody in
    the Albanian press. On the attack eval two of the seven Albanian
    attackers it could not name were Venko Filipçe, who the registry
    has held all along under his Cyrillic name and a transliteration
    nobody writes.

    This is an identity key, so folding it moves entities: a stored row
    canonicalised before this change keeps its old key and a new row
    appears beside it. That costs a reprocess on a database that has
    Albanian-named entities in it, and nothing on one that does not.
    """
    value = unicodedata.normalize("NFKC", str(value or ""))
    value = value.replace("’", "'").replace("`", "'")
    value = re.sub(r"[‐‑‒–—−]", "-", value)
    value = " ".join(value.casefold().split())
    for letter, replacement in ALBANIAN_LETTERS.items():
        value = value.replace(letter, replacement)
    value = re.sub(r"\b(mr|mrs|ms|dr|prof|sr|jr)\b\.?\s*", "", value)
    return value.strip()


def alias_value(raw: str | dict) -> str:
    """Return the surface value from a simple or policy-bearing alias."""
    if isinstance(raw, dict):
        return str(raw.get("value", "")).strip()
    return str(raw or "").strip()


def name_tokens(value: str) -> tuple[str, ...]:
    """The words an alias is matched on.

    Public because anything deciding whether one name is part of another has
    to split it the way the matcher does. "Адили-Емини" is two words, not one,
    and its transliteration "Adili Emini" is also two -- a caller counting
    whitespace would call the first a single word and get the comparison
    backwards.
    """
    return tuple(_WORD_RE.findall(canonicalize(value)))


def _search_form(value: str) -> str:
    return " ".join(name_tokens(value))


def _looks_like_acronym(value: str) -> bool:
    letters = "".join(character for character in value if character.isalpha())
    return 2 <= len(letters) <= 5 and letters == letters.upper()


@dataclass(frozen=True)
class AliasRule:
    value: str
    languages: tuple[str, ...] = ()
    requires_any: tuple[str, ...] = ()
    requires_any_in_document: tuple[str, ...] = ()
    excludes_any: tuple[str, ...] = ()
    excludes_following: tuple[str, ...] = ()
    excludes_any_in_document: tuple[str, ...] = ()
    publishable: bool = True
    case_sensitive: bool = False

    @classmethod
    def from_config(cls, raw: str | dict) -> "AliasRule":
        if isinstance(raw, str):
            value = raw.strip()
            data: dict = {}
        elif isinstance(raw, dict):
            data = raw
            value = alias_value(raw)
        else:
            raise ValueError(f"Alias must be a string or object, got {type(raw).__name__}")
        if not value:
            raise ValueError("Alias value cannot be empty")
        return cls(
            value=value,
            languages=tuple(str(item).casefold() for item in data.get("languages", []) if item),
            requires_any=tuple(str(item).casefold() for item in data.get("requires_any", []) if item),
            requires_any_in_document=tuple(
                str(item)
                for item in [
                    *data.get("requires_any_in_document", []),
                    *(party_context_terms()
                      if data.get("requires_party_context") else []),
                ]
                if item
            ),
            excludes_any_in_document=tuple(
                str(item) for item in data.get("excludes_any_in_document", []) if item
            ),
            excludes_any=tuple(str(item).casefold() for item in data.get("excludes_any", []) if item),
            excludes_following=tuple(
                canonicalize(item)
                for item in [
                    *data.get("excludes_following", []),
                    *(foreign_institution_exclusions()
                      if data.get("excludes_foreign_states") else []),
                ]
                if item
            ),
            publishable=bool(data.get("publishable", True)),
            case_sensitive=bool(data.get("case_sensitive", _looks_like_acronym(value))),
        )

    @property
    def key(self) -> str:
        return _search_form(self.value)

    def blocked_by_what_follows(self, following: str) -> bool:
        """Whether the words right after the alias hand it to somebody else.

        `following` is the canonicalized remainder of the text from the end
        of the match. "Владата" followed by "на Романија" is Romania's
        government; followed by "на Република Северна Македонија", or by
        anything else at all, it is ours.
        """
        return any(following.startswith(term) for term in self.excludes_following)

    def allows(self, context: str, language: str, *, document: str = "") -> bool:
        """Decide whether this alias may fire on one span.

        `document` is the whole article, already canonicalized. A surname
        guarded by `requires_any_in_document` needs the person named in full
        somewhere in the piece, which is how a newsroom writes: the full name
        on first mention, the surname after it. Without that evidence the
        alias stays silent -- so an empty `document` refuses the match rather
        than waving it through, because a caller that forgot to pass the text
        has no evidence either.

        `excludes_any_in_document` is the other half. A surname that means one
        person in ordinary coverage stops meaning them the moment the piece
        also names their namesake: "Џафери" is Талат until Муса is in the room
        too, and then it is nobody in particular. Naming the namesakes is the
        only way to say that, and it is worth saying -- the alternative is a
        confident attribution decided by alphabetical order.
        """
        if self.languages and language.casefold() not in self.languages:
            return False
        folded = canonicalize(context)
        if self.requires_any and not any(canonicalize(term) in folded for term in self.requires_any):
            return False
        if self.requires_any_in_document and not any(
            canonicalize(term) in document for term in self.requires_any_in_document
        ):
            return False
        if any(canonicalize(term) in document for term in self.excludes_any_in_document):
            return False
        if self.excludes_any and any(canonicalize(term) in folded for term in self.excludes_any):
            return False
        return True


@dataclass(frozen=True)
class RegistryEntity:
    name: str
    canonical_name: str
    entity_type: str
    aliases: tuple[AliasRule, ...]


@dataclass(frozen=True)
class RegistryMatch:
    entity: RegistryEntity
    alias: AliasRule
    start: int
    end: int
    text: str


class EntityRegistry:
    """Load, validate, and match a country entity registry."""

    def __init__(self, entities: Iterable[RegistryEntity], *, country_code: str = ""):
        self.entities = tuple(entities)
        self.country_code = country_code
        self.issues = self._validate()
        fatal = [issue for issue in self.issues if issue["severity"] == "error"]
        if fatal:
            detail = "; ".join(issue["message"] for issue in fatal[:5])
            raise ValueError(f"Invalid entity registry: {detail}")
        self._aliases_by_first_token: dict[str, list[tuple[tuple[str, ...], RegistryEntity, AliasRule]]] = {}
        for entity in self.entities:
            for alias in entity.aliases:
                tokens = name_tokens(alias.value)
                if not tokens:
                    continue
                self._aliases_by_first_token.setdefault(tokens[0], []).append((tokens, entity, alias))
        for candidates in self._aliases_by_first_token.values():
            candidates.sort(key=lambda item: (-len(item[0]), item[1].name))

    @classmethod
    def load(cls, path: Path) -> "EntityRegistry":
        if not path.exists():
            return cls(())
        with path.open(encoding="utf-8") as handle:
            data = yaml.safe_load(handle) or {}
        return cls.from_data(data)

    @classmethod
    def from_data(cls, data: dict) -> "EntityRegistry":
        entities: list[RegistryEntity] = []
        for row_number, item in enumerate(data.get("entities", []), start=1):
            name = str(item.get("name", "")).strip()
            entity_type = str(item.get("type", "")).strip()
            if not name:
                raise ValueError(f"Entity row {row_number} has no name")
            if entity_type not in ENTITY_TYPES:
                raise ValueError(f"Entity {name!r} has invalid type {entity_type!r}")
            # An entity's own name is always an alias. It is added last so
            # that an entry spelling the name out in the alias list -- the
            # only way to give it a rule, since a name is a bare string --
            # wins rather than being discarded as a duplicate. "Алтернатива"
            # is a party and an ordinary noun, and needs to be case
            # sensitive; before this it silently could not be.
            aliases = [AliasRule.from_config(raw) for raw in item.get("aliases", []) or []]
            aliases.append(AliasRule.from_config(name))
            unique: dict[str, AliasRule] = {}
            for alias in aliases:
                unique.setdefault(alias.key, alias)
            entities.append(RegistryEntity(
                name=name,
                canonical_name=canonicalize(name),
                entity_type=entity_type,
                aliases=tuple(unique.values()),
            ))
        return cls(entities, country_code=str(data.get("country_code", "")))

    def _validate(self) -> list[dict[str, str]]:
        issues: list[dict[str, str]] = []
        canonical_owners: dict[tuple[str, str], str] = {}
        alias_owners: dict[str, set[str]] = {}
        for entity in self.entities:
            identity = (entity.canonical_name, entity.entity_type)
            if identity in canonical_owners:
                issues.append({
                    "severity": "error",
                    "code": "duplicate_canonical",
                    "message": f"{entity.name!r} duplicates {canonical_owners[identity]!r}",
                })
            canonical_owners[identity] = entity.name
            for alias in entity.aliases:
                alias_owners.setdefault(alias.key, set()).add(entity.name)
                if len(alias.key) < 2:
                    issues.append({
                        "severity": "error",
                        "code": "alias_too_short",
                        "message": f"Alias {alias.value!r} for {entity.name!r} is too short",
                    })
        for alias, owners in alias_owners.items():
            if len(owners) > 1:
                issues.append({
                    "severity": "error",
                    "code": "alias_collision",
                    "message": f"Alias {alias!r} belongs to {', '.join(sorted(owners))}",
                })
        return issues

    def match(self, text: str, *, language: str = "") -> list[RegistryMatch]:
        """Return longest non-overlapping matches in near-linear token time."""
        word_matches = list(_WORD_RE.finditer(text))
        tokens = [canonicalize(item.group(0)) for item in word_matches]
        document = canonicalize(text)
        accepted: list[RegistryMatch] = []
        token_index = 0
        while token_index < len(tokens):
            found_match = None
            for alias_tokens, entity, alias in self._aliases_by_first_token.get(tokens[token_index], []):
                end_index = token_index + len(alias_tokens)
                if tuple(tokens[token_index:end_index]) != alias_tokens:
                    continue
                if alias.case_sensitive:
                    observed = tuple(
                        unicodedata.normalize("NFKC", item.group(0))
                        for item in word_matches[token_index:end_index]
                    )
                    expected = tuple(_WORD_RE.findall(unicodedata.normalize("NFKC", alias.value)))
                    if observed != expected:
                        continue
                start = word_matches[token_index].start()
                end = word_matches[end_index - 1].end()
                if alias.excludes_following and alias.blocked_by_what_follows(
                    canonicalize(text[end:end + _FOLLOWING_WINDOW])
                ):
                    continue
                context = self.context_for_span(text, start, end)
                if alias.allows(context, language, document=document):
                    found_match = RegistryMatch(
                        entity=entity,
                        alias=alias,
                        start=start,
                        end=end,
                        text=text[start:end],
                    )
                    break
            if found_match is None:
                token_index += 1
                continue
            accepted.append(found_match)
            token_index += len(name_tokens(found_match.alias.value))
        return accepted

    @staticmethod
    def context_for_span(text: str, start: int, end: int, *, limit: int = 500) -> str:
        left = max(
            text.rfind("\n", 0, start),
            text.rfind(".", 0, start),
            text.rfind("!", 0, start),
            text.rfind("?", 0, start),
        )
        sentence_start = 0 if left < 0 else left + 1
        right_positions = [
            position
            for marker in ("\n", ".", "!", "?")
            if (position := text.find(marker, end)) >= 0
        ]
        sentence_end = min(right_positions) + 1 if right_positions else len(text)
        context = " ".join(text[sentence_start:sentence_end].split())
        return _fit(context, limit)


@functools.lru_cache(maxsize=4)
def load_country_registry(country_code: str = "mk") -> "EntityRegistry":
    """The curated name list for a country, loaded once.

    Lives here rather than beside one of its callers: the chat, the
    watchlist resolver and the extractor all want the same object, and
    three private copies of the path arithmetic is how two of them end
    up reading a different file.
    """
    code_to_file = {"mk": "north_macedonia"}
    name = code_to_file.get(country_code, country_code)
    path = settings.countries_dir.parent / "entities" / f"{name}.yaml"
    return EntityRegistry.load(path)
