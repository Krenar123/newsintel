"""What an institution's short name is allowed to claim.

The surname work asked whether an alias points at one person. This asks the
same of institutions and places, and the answer came out differently, so the
rule did too.

A person's bare surname is fixed by requiring their full name nearby, because
that is how the mention got into the piece: full name first, surname after.
An institution has no such habit. Macedonian press writes "Владата" from the
first word to the last and never writes "Влада на Република Северна
Македонија" at all, so requiring the full name would delete the entity from
its own coverage. What makes an institution ambiguous is not who else is
called that -- it is which country's it is, and the text says so directly,
in the words immediately after.

Measured over the 52,264-article legal corpus, the aliases that were wrong:

    Вреди       5 hits, all the verb "вреди", is worth
    Алтернатива 6 hits, all the ordinary noun
    МНР         4 hits, all "максимално ниво на резидуи" in pesticide law
    Владата   146 hits, every one a foreign government in a treaty

Locations were audited the same way and nothing was found: no alias collided
with a street name, a region, or an ordinary word, and the municipality
matches were all genuinely those municipalities.
"""

import pathlib

import pytest
import yaml

from src.processing.entity_registry import (
    EntityRegistry,
    canonicalize,
    foreign_institution_exclusions,
)

REGISTRY_PATH = (
    pathlib.Path(__file__).resolve().parents[1]
    / "config" / "entities" / "north_macedonia.yaml"
)


@pytest.fixture(scope="module")
def registry():
    return EntityRegistry.load(REGISTRY_PATH)


@pytest.fixture(scope="module")
def entities():
    return yaml.safe_load(REGISTRY_PATH.read_text(encoding="utf-8"))["entities"]


def _names(registry, text):
    return sorted({match.entity.name for match in registry.match(text)})


# -- whose institution is it -----------------------------------------------

@pytest.mark.parametrize("text,expected", [
    ("Владата денеска ја усвои предлог-буџетот.",
     ["Влада на Република Северна Македонија"]),
    ("Владата на Србија го повика амбасадорот.", ["Србија"]),
    ("Владата на Република Србија донесе одлука.", ["Србија"]),
    ("Собранието на Косово ја изгласа резолуцијата.", ["Косово"]),
    ("Собранието ја изгласа резолуцијата.",
     ["Собрание на Република Северна Македонија"]),
])
def test_an_institution_belongs_to_the_country_the_text_names(registry, text, expected):
    assert _names(registry, text) == expected


def test_a_country_merely_mentioned_does_not_take_our_government(registry):
    """The reason this reads the next few words and not the sentence."""
    text = "Владата донесе одлука за односите со Србија."
    assert "Влада на Република Северна Македонија" in _names(registry, text)


def test_a_treaty_naming_two_governments_keeps_ours_and_drops_theirs(registry):
    """The case that decided the mechanism.

    A sentence-scoped rule throws ours away along with theirs. Over the legal
    corpus, which is thick with bilateral treaties, that cost 323 correct
    matches to remove 33 wrong ones. Reading what directly follows costs
    nothing: 146 foreign governments refused, no Macedonian one lost.
    """
    text = ("Договорот меѓу Владата на Република Македонија и Владата на "
            "Романија за соработка е ратификуван.")
    matched = [
        match.text for match in registry.match(text)
        if match.entity.name == "Влада на Република Северна Македонија"
    ]
    assert matched == ["Владата"]


def test_the_exclusion_list_is_the_one_the_code_defines(entities):
    """The registry says which aliases are national, not which states exist.

    Twenty-two states spelled out on each of four aliases is data nobody
    will keep straight. The flag is the whole entry; the list has one home.
    """
    flagged = [
        (entity["name"], alias["value"])
        for entity in entities
        for alias in entity.get("aliases") or []
        if isinstance(alias, dict) and alias.get("excludes_foreign_states")
    ]
    assert sorted(flagged) == [
        ("Влада на Република Северна Македонија", "Влада"),
        ("Влада на Република Северна Македонија", "Владата"),
        ("Собрание на Република Северна Македонија", "Собрание"),
        ("Собрание на Република Северна Македонија", "Собранието"),
    ]
    assert len(foreign_institution_exclusions()) == 44


# -- an institution's name that is also an ordinary word -------------------

@pytest.mark.parametrize("text,expected", [
    ("Коалицијата ВРЕДИ освои осум мандати.", ["ВЛЕН"]),
    ("Еден денар вреди сто стари денари.", []),
    ("Алтернатива излезе од владејачката коалиција.", ["Алтернатива"]),
    ("не постои економски исплатлива алтернатива на шемата", []),
    ("МНР реагираше на изјавата од Атина.", ["МНР"]),
    ("определувањето на МНР на резидуи од фитофармацевтски производи", []),
])
def test_a_name_that_is_also_a_word_needs_more_than_the_word(registry, text, expected):
    assert _names(registry, text) == expected


def test_the_coalition_is_spelled_the_way_the_press_spells_it(entities):
    """"Вреди" is a verb; "ВРЕДИ" is a brand, and caps make it case sensitive.

    Deleting the alias would have lost the coalition its most common name.
    Writing it as the press writes it keeps the name and drops the verb.
    """
    vlen = next(entity for entity in entities if entity["name"] == "ВЛЕН")
    assert "ВРЕДИ" in vlen["aliases"]
    assert "Вреди" not in vlen["aliases"]


def test_an_alias_written_out_may_overrule_the_entity_name(registry):
    """A name is a bare string and so can carry no rule of its own.

    "Алтернатива" is the entity's name and an ordinary noun, and the only
    way to make it case sensitive is to repeat it in the alias list. That
    used to be discarded as a duplicate of the name.
    """
    alias = next(
        alias
        for entity in registry.entities if entity.name == "Алтернатива"
        for alias in entity.aliases if alias.value == "Алтернатива"
    )
    assert alias.case_sensitive is True


# -- places ----------------------------------------------------------------

@pytest.mark.parametrize("text,expected", [
    ("Градот Скопје е посебна единица на локална самоуправа.", ["Скопје"]),
    ("патот Титов Велес - Штип", ["Велес", "Штип"]),
    ("Република Македонија е суверена држава.", ["Северна Македонија"]),
    ("Qeveria e Maqedonisë së Veriut vendosi.", ["Северна Македонија"]),
])
def test_places_resolve_to_the_place(registry, text, expected):
    assert _names(registry, text) == expected


# --------------------------------------------------------------------------
# A party whose name is an ordinary word
#
# Левица is "the left", Беса is the Albanian word of honour, ДОМ is "home",
# ГРОМ is "thunder", ЗНАМ is "I know". None of them matched anything in the
# legal corpus, because laws do not discuss parties, so there is no
# measurement here -- only facts about the two languages, and each of the
# five needed a different answer.
#
# Capitals settle running prose, where the ordinary word is lower case. They
# settle nothing in an all-capitals headline, where every word looks like an
# acronym, and nothing at all for a name like Besa that a person can have.
# What separates those readings is what the rest of the piece is about.
# --------------------------------------------------------------------------

@pytest.mark.parametrize("text,expected", [
    ("Левица побара вонредна седница.", ["Левица"]),
    ("европската левица изгуби поддршка", []),
    ("ДОМ не освои пратеник на последните избори.", ["ДОМ"]),
    ("ОТВОРЕН НОВИОТ ДОМ ЗА СТАРИ ЛИЦА ВО БИТОЛА", ["Битола"]),
    ("Движењето ЗНАМ влезе во коалицијата.", ["ЗНАМ"]),
    ("ЗНАМ ШТО НАПРАВИВ МИНАТОТО ЛЕТО", []),
    ("ГРОМ не се пријави на изборите.", ["ГРОМ"]),
    ("ГРОМ УДРИ ВО КУЌА ВО СКОПЈЕ", ["Скопје"]),
    ("Беса го напушти коалициониот договор.", ["Движење Беса"]),
    ("besa është fjala e nderit", []),
    ("Besa fitoi cmimin letrar te vitit.", []),
    ("Lideri i Besa foli per koalicionin.", ["Движење Беса"]),
])
def test_a_party_named_after_a_word_needs_the_piece_to_be_about_politics(
    registry, text, expected
):
    assert _names(registry, text) == expected


def test_the_stems_survive_the_endings_the_languages_add(registry):
    """"коалициј" is not in "коалициониот договор", and that is the usual case.

    Macedonian builds adjectives off these stems as readily as nouns, and a
    stem cut to the noun misses every adjective form. The first list did,
    which left the party silent in the sentence most likely to name it.
    """
    for phrase in ("коалициониот договор", "партиски став", "опозициска партија",
                   "изборен молк", "пратеничка група"):
        assert _names(registry, f"Беса и {phrase}.") == ["Движење Беса"]


def test_party_context_is_required_not_excluded(registry):
    """The direction this fails in is the whole reason it is allowed.

    A requirement that misses turns into a mention not found. An exclusion
    that misses turns into a care home attributed to a political party, and
    published at confidence 1.0.
    """
    alias = next(
        alias
        for entity in registry.entities if entity.name == "ДОМ"
        for alias in entity.aliases if alias.value == "ДОМ"
    )
    assert alias.requires_any_in_document
    assert not alias.excludes_any
    assert not alias.excludes_any_in_document


def test_the_party_vocabulary_leaves_out_the_words_that_do_not_separate(registry):
    """"влада", "министер" and "собрание" are not evidence of a party.

    A story about a care home called ДОМ can carry all three -- the minister
    visited, the Assembly passed the law. A term that does not separate the
    two readings only makes the guard look stronger than it is.
    """
    from src.processing.entity_registry import PARTY_CONTEXT

    for word in ("влада", "министер", "собрание", "политик", "qeveri", "kuvend"):
        assert word not in PARTY_CONTEXT
    text = "Министерот и Владата го отворија ДОМОТ; ДОМ за стари лица во Собранието."
    assert "ДОМ" not in _names(registry, text)


@pytest.mark.parametrize("text", [
    "Lideri i partisë tha se besa është fjala e nderit.",
    "Пратеникот рече дека беса е збор на честа во коалицијата.",
])
def test_the_word_stays_a_word_even_in_a_political_piece(registry, text):
    """Party context and capitals each answer a different half.

    A piece about party politics can use the ordinary word in passing, and
    then context says nothing -- only the capital does. Testing the word in
    a piece that is not political leaves the capital untested, because the
    requirement has already refused the match on its own.
    """
    assert "Движење Беса" not in _names(registry, text)
