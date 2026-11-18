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
# roughly a coin toss outside the handful of names everyone knows.
#
# It has shrunk once. "Димовски", "Милевски", "Спасовски" and "Џафери" were
# taken off it on 18 November 2026 and guarded instead: the first was the one
# alias still producing false matches in the legal corpus, and the other
# three were each shared with a sitting MP who had been denied the same alias
# for exactly that reason.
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
    ("Венко Филипче", "Filipce"),
    ("Венко Филипче", "Filipche"),
    ("Венко Филипче", "Филипче"),
    ("Гордана Силјановска-Давкова", "Siljanovska-Davkova"),
    ("Гордана Силјановска-Давкова", "Гордана Силјановска"),
    ("Гордана Силјановска-Давкова", "Силјановска-Давкова"),
    ("Димитар Апасиев", "Apasiev"),
    ("Димитар Апасиев", "Апасиев"),
    ("Димитар Ковачевски", "Kovachevski"),
    ("Димитар Ковачевски", "Ковачевски"),
    ("Зоран Заев", "Zaev"),
    ("Зоран Заев", "Заев"),
    ("Изет Меџити", "Mexhiti"),
    ("Изет Меџити", "Меџити"),
    ("Максим Димитриевски", "Dimitrievski"),
    ("Максим Димитриевски", "Димитриевски"),
    ("Моника Зајкова", "Zajkova"),
    ("Моника Зајкова", "Зајкова"),
    ("Никола Груевски", "Gruevski"),
    ("Никола Груевски", "Груевски"),
    ("Радмила Шекеринска", "Sekerinska"),
    ("Радмила Шекеринска", "Шекеринска"),
    ("Стево Пендаровски", "Pendarovski"),
    ("Стево Пендаровски", "Пендаровски"),
    ("Тимчо Муцунски", "Mucunski"),
    ("Тимчо Муцунски", "Муцунски"),
    ("Христијан Мицкоски", "Mickoski"),
    ("Христијан Мицкоски", "Mickovski"),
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
    """Aliases that are a piece of the person's name rather than all of it.

    Counted in words, not compared word for word. Checking that the alias's
    words are a subset of the name's looks stricter and is weaker: a Latin
    alias someone wrote by hand need not match the mechanical
    transliteration, and when it does not, the subset test decides it is not
    a partial name at all and waves it through. "Xhaferi" is how Albanian
    press writes Џафери and transliterates mechanically to "Dzaferi", so it
    escaped this check entirely -- as did "Mexhiti", "Filipce", "Sekerinska"
    and "Mickovski". Fewer words than the full name is the whole test.
    """
    full = len(name_tokens(entity["name"]))
    for alias in entity.get("aliases") or []:
        count = len(name_tokens(_surface(alias)))
        if 0 < count < full:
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
    """A guard that names somebody else can never fire for the right reason.

    Scoped to people. An institution's aliases carry rules of a different
    shape -- an unqualified "Владата" is this country's government and says
    so by excluding the others, not by requiring a fuller name of itself,
    because the press never writes the fuller name.
    """
    for entity in entities:
        if entity["type"] != "person":
            continue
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
        if entity["type"] != "person":
            continue
        partial = {id(alias) for alias in _partial_aliases(entity)}
        for alias in entity.get("aliases") or []:
            if isinstance(alias, dict) and alias.get("requires_any_in_document"):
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


# --------------------------------------------------------------------------
# The other half of a guard
#
# Requiring the full name is not enough on its own for a surname two sitting
# MPs share. "Талат Џафери ... Џафери рече" resolves correctly; so does "Муса
# Џафери ... Џафери рече", because Муса's own full name matches and Талат's
# guard does not. But a piece naming both in full leaves a bare "Џафери"
# that genuinely means neither, and whoever holds the alias would take it --
# a confident attribution decided by nothing but alphabetical order.
#
# `excludes_any_in_document` says so out loud: the surname is Талат's until
# the namesake is in the room, and then it is nobody's.
# --------------------------------------------------------------------------

def test_an_exclusion_names_somebody_other_than_its_owner(entities):
    """Excluding your own name switches the alias off permanently."""
    for entity in entities:
        if entity["type"] != "person":
            continue
        for alias in entity.get("aliases") or []:
            if not isinstance(alias, dict):
                continue
            for term in alias.get("excludes_any_in_document") or []:
                assert canonicalize(term) != canonicalize(entity["name"]), (
                    f"{entity['name']}: alias {alias['value']!r} excludes itself"
                )


def test_every_excluded_namesake_is_a_person_the_registry_holds(entities):
    """An exclusion naming nobody real protects against nothing.

    If a namesake leaves the registry the exclusion becomes dead text, and
    dead text is how a guard quietly stops guarding.
    """
    known = {canonicalize(entity["name"]) for entity in entities}
    for entity in entities:
        if entity["type"] != "person":
            continue
        for alias in entity.get("aliases") or []:
            if not isinstance(alias, dict):
                continue
            terms = alias.get("excludes_any_in_document") or []
            named = [term for term in terms if canonicalize(term) in known]
            assert not terms or named, (
                f"{entity['name']}: alias {alias['value']!r} excludes "
                f"{terms}, none of whom the registry holds"
            )


@pytest.mark.parametrize("text,expected", [
    ("Џафери денеска се обрати.", set()),
    ("Талат Џафери го отвори. Џафери рече дека рокот истекува.", {"Талат Џафери"}),
    ("Муса Џафери го отвори. Џафери рече дека рокот истекува.", {"Муса Џафери"}),
    ("Talat Xhaferi hapi seancen. Xhaferi tha se afati skadon.", {"Талат Џафери"}),
    ("Оливер Спасовски изјави. Спасовски додаде.", {"Оливер Спасовски"}),
    ("Емил Спасовски изјави. Спасовски додаде.", {"Емил Спасовски"}),
    ("Горан Милевски гласаше. Милевски се повлече.", {"Горан Милевски"}),
    ("Пеце Милевски гласаше. Милевски се повлече.", {"Пеце Милевски"}),
    ("нивата на Димо Димовски се граничи со патот.", set()),
])
def test_the_four_shared_surnames_resolve_through_the_shipped_registry(text, expected):
    registry = EntityRegistry.load(REGISTRY_PATH)
    people = {
        match.entity.name
        for match in registry.match(text)
        if match.entity.entity_type == "person"
    }
    assert people == expected


def test_a_surname_both_namesakes_share_is_claimed_by_neither():
    """The case the exclusion exists for, and the one a set of names hides.

    "Талат Џафери и Муса Џафери присуствуваа. Џафери замина." already matches
    Талат on his full name, so asking which people the piece mentions gives
    the same answer whether or not the trailing "Џафери" was quietly added to
    his tally. The question has to be how many times he was matched, and
    where. Without the exclusion there is a third match, over a surname that
    means neither man.
    """
    registry = EntityRegistry.load(REGISTRY_PATH)
    text = "Талат Џафери и Муса Џафери присуствуваа. Џафери замина."
    matches = [
        (match.entity.name, match.text)
        for match in registry.match(text)
        if match.entity.entity_type == "person"
    ]
    assert matches == [("Талат Џафери", "Талат Џафери"), ("Муса Џафери", "Муса Џафери")]


def test_the_namesake_does_not_have_to_be_named_first():
    """The document guard reads the whole piece, so order cannot matter.

    A piece that mentions Талат, uses the bare surname, and only later brings
    up Муса is the same ambiguity arriving in a less convenient order.
    """
    registry = EntityRegistry.load(REGISTRY_PATH)
    text = "Талат Џафери отвори. Џафери замина. Подоцна Муса Џафери реагираше."
    bare = [
        match for match in registry.match(text)
        if match.entity.entity_type == "person" and match.text == "Џафери"
    ]
    assert bare == []
