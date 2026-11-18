"""What the shipped entity registry is allowed to claim.

The registry is the only automatic publication path in this product. A match
through it carries confidence 1.0 and provenance "curated_lexicon", and
nothing downstream distinguishes a match on someone's full name from a match
on their surname alone. So the surname has to earn it.

The measurement that produced these rules: every alias in the registry run
over 52,264 articles of Macedonian law. Laws barely name anyone -- a handful
of cadastral landowners and the odd official -- and even there, 18 of the 108
surnames generated for sitting MPs matched a different real person, and one
matched no person at all. 56 confident attributions, every one of them wrong:

    Села       10 hits, all of them the plural of "село", village
    Цеков       Киро Цеков and Иљо Цеков, not the MP Миле Цеков
    Андонов     Ѓорѓе Андонов, not Мито Андонов
    Попов       Атанас Попов, not Сергеј Попов
    Иванов      Сотир Иванов, not Душко Иванов
    ... and 13 more

A news corpus names people on every line. The rate there is worse, not better.
"""

import pathlib

import pytest
import yaml

from src.ingestion.assembly_open_data import SURNAMES_THAT_ARE_ALSO_WORDS
from src.processing.entity_registry import EntityRegistry, canonicalize, name_tokens
from src.search.normalization import cyrillic_to_latin

REGISTRY_PATH = (
    pathlib.Path(__file__).resolve().parents[1]
    / "config" / "entities" / "north_macedonia.yaml"
)

# The bare surnames that predate the generator. Each one is a person whose
# surname means one person in Macedonian political coverage -- Мицкоски,
# Заев, Ахмети -- and each is a human decision, not a derived one.
#
# This list is a ratchet, not an endorsement. It may shrink; it must not grow.
# A new entry here means somebody has handed one more surname to whoever else
# in the country happens to have it, and the measurement above says that is
# roughly a coin toss outside the handful of names everyone knows. Several
# already on it are not in that handful: "Димовски" is the one alias still
# producing false matches in the legal corpus, and "Милевски", "Спасовски"
# and "Џафери" are each shared with a sitting MP who was denied the same
# alias for exactly that reason.
UNGUARDED_BARE_SURNAMES = {
    ("Али Ахмети", "Ahmeti"),
    ("Али Ахмети", "Ахмети"),
    ("Арбен Таравари", "Taravari"),
    ("Арбен Таравари", "Таравари"),
    ("Африм Гаши", "Gashi"),
    ("Африм Гаши", "Гаши"),
    ("Билал Касами", "Kasami"),
    ("Билал Касами", "Касами"),
    ("Бујар Османи", "Osmani"),
    ("Бујар Османи", "Османи"),
    ("Венко Филипче", "Filipche"),
    ("Венко Филипче", "Филипче"),
    ("Горан Милевски", "Милевски"),
    ("Гордана Силјановска-Давкова", "Siljanovska-Davkova"),
    ("Гордана Силјановска-Давкова", "Гордана Силјановска"),
    ("Гордана Силјановска-Давкова", "Силјановска-Давкова"),
    ("Димитар Апасиев", "Apasiev"),
    ("Димитар Апасиев", "Апасиев"),
    ("Димитар Ковачевски", "Kovachevski"),
    ("Димитар Ковачевски", "Ковачевски"),
    ("Зоран Заев", "Zaev"),
    ("Зоран Заев", "Заев"),
    ("Изет Меџити", "Меџити"),
    ("Љупчо Димовски", "Димовски"),
    ("Максим Димитриевски", "Dimitrievski"),
    ("Максим Димитриевски", "Димитриевски"),
    ("Моника Зајкова", "Zajkova"),
    ("Моника Зајкова", "Зајкова"),
    ("Никола Груевски", "Gruevski"),
    ("Никола Груевски", "Груевски"),
    ("Оливер Спасовски", "Spasovski"),
    ("Оливер Спасовски", "Спасовски"),
    ("Радмила Шекеринска", "Шекеринска"),
    ("Стево Пендаровски", "Pendarovski"),
    ("Стево Пендаровски", "Пендаровски"),
    ("Талат Џафери", "Џафери"),
    ("Тимчо Муцунски", "Mucunski"),
    ("Тимчо Муцунски", "Муцунски"),
    ("Христијан Мицкоски", "Mickoski"),
    ("Христијан Мицкоски", "Мицкоски"),
}


@pytest.fixture(scope="module")
def entities():
    data = yaml.safe_load(REGISTRY_PATH.read_text(encoding="utf-8"))
    return data["entities"]


def _surface(alias):
    return alias if isinstance(alias, str) else str(alias.get("value", ""))


def _folded(value):
    """Name words with the alphabet taken out of the question.

    "Nikolovski" is a piece of "Љупчо Николовски" and has not one character
    in common with it. Comparing the scripts as they are written would call
    every transliterated surname a whole separate name and wave it through
    unguarded.
    """
    return set(name_tokens(cyrillic_to_latin(canonicalize(value))))


def _partial_aliases(entity):
    """Aliases that are a piece of the person's name rather than all of it."""
    full = _folded(entity["name"])
    for alias in entity.get("aliases") or []:
        tokens = _folded(_surface(alias))
        if tokens and tokens < full:
            yield alias


def test_no_new_bare_surname_enters_the_registry(entities):
    found = {
        (entity["name"], _surface(alias))
        for entity in entities
        if entity["type"] == "person"
        for alias in _partial_aliases(entity)
        if isinstance(alias, str)
    }
    assert found <= UNGUARDED_BARE_SURNAMES, (
        "a partial name was added without a guard: "
        f"{sorted(found - UNGUARDED_BARE_SURNAMES)}"
    )


def test_every_guarded_alias_requires_the_person_it_belongs_to(entities):
    """A guard that names somebody else can never fire for the right reason."""
    for entity in entities:
        for alias in entity.get("aliases") or []:
            if not isinstance(alias, dict):
                continue
            terms = alias.get("requires_any_in_document") or []
            assert terms, f"{entity['name']}: alias {alias} has an empty guard"
            surname = name_tokens(cyrillic_to_latin(canonicalize(entity["name"])))[-1]
            assert any(surname in _folded(term) for term in terms), (
                f"{entity['name']}: guard {terms} does not name them"
            )


def test_a_guard_is_only_ever_put_on_a_partial_name(entities):
    """A full name needs no guard, and guarding one would be a silent loss."""
    for entity in entities:
        partial = {id(alias) for alias in _partial_aliases(entity)}
        for alias in entity.get("aliases") or []:
            if isinstance(alias, dict):
                assert id(alias) in partial, (
                    f"{entity['name']}: {alias['value']!r} is a whole name, "
                    "guarding it only loses matches"
                )


def test_a_surname_that_is_an_ordinary_word_is_not_an_alias_in_either_script(entities):
    """Зиадин Села's surname is also the plural of "village".

    A guard does not save this one. The guard asks whether the piece names
    him; a piece that names him may well also be about villages, and then the
    noun matches as the man. The only safe answer is not to claim the word.
    """
    for entity in entities:
        for alias in entity.get("aliases") or []:
            folded = cyrillic_to_latin(canonicalize(_surface(alias)))
            assert folded not in SURNAMES_THAT_ARE_ALSO_WORDS, (
                f"{entity['name']} claims {_surface(alias)!r}, an ordinary word"
            )


def test_the_shipped_registry_still_loads_and_validates(entities):
    registry = EntityRegistry.load(REGISTRY_PATH)
    assert len(registry.entities) == len(entities)
    assert [issue for issue in registry.issues if issue["severity"] == "error"] == []


def test_a_guarded_surname_does_not_fire_on_a_namesake_in_the_real_registry():
    """The end-to-end case, through the file that actually ships."""
    registry = EntityRegistry.load(REGISTRY_PATH)
    namesake = "Нивата на Киро Цеков се граничи со патот кон селото."
    assert [m.entity.name for m in registry.match(namesake)] == []

    named = "Миле Цеков поднесе амандман. Цеков рече дека рокот е прекраток."
    assert {m.entity.name for m in registry.match(named)} == {"Миле Цеков"}
