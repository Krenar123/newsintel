from pathlib import Path

import pytest

from src.processing.entities import EntityExtractor
from src.processing.entity_registry import (
    AliasRule,
    EntityRegistry,
    RegistryEntity,
    canonicalize,
    name_tokens,
)


def _registry(*entities):
    return EntityRegistry(entities, country_code="mk")


def _entity(name, entity_type, *aliases):
    return RegistryEntity(
        name=name,
        canonical_name=canonicalize(name),
        entity_type=entity_type,
        aliases=tuple(AliasRule.from_config(alias) for alias in (name, *aliases)),
    )


def test_registry_accepts_unicode_dash_and_spacing_variants():
    registry = _registry(_entity("ВМРО-ДПМНЕ", "organization", "VMRO-DPMNE"))

    matches = registry.match("VMRO – DPMNE и ВМРО ДПМНЕ одржаа средба.", language="mk")

    assert [match.entity.name for match in matches] == ["ВМРО-ДПМНЕ", "ВМРО-ДПМНЕ"]
    assert [match.alias.value for match in matches] == ["VMRO-DPMNE", "ВМРО-ДПМНЕ"]


def test_registry_prefers_longest_alias_without_double_counting():
    registry = _registry(
        _entity("Северна Македонија", "location", "Македонија"),
        _entity("Македонска опера", "organization"),
    )

    matches = registry.match("Северна Македонија и Македонска опера.", language="mk")

    assert [(match.entity.name, match.text) for match in matches] == [
        ("Северна Македонија", "Северна Македонија"),
        ("Македонска опера", "Македонска опера"),
    ]


def test_registry_rejects_alias_owned_by_two_entities():
    with pytest.raises(ValueError, match="Alias 'shared name'"):
        _registry(
            _entity("Прво лице", "person", "Shared Name"),
            _entity("Второ лице", "person", "Shared Name"),
        )


def test_context_guard_controls_ambiguous_alias():
    guarded = AliasRule.from_config({
        "value": "Центарот",
        "requires_any": ["управување со кризи", "ЦУК"],
        "excludes_any": ["трговски центар"],
    })
    registry = _registry(RegistryEntity(
        name="Центар за управување со кризи",
        canonical_name=canonicalize("Центар за управување со кризи"),
        entity_type="organization",
        aliases=(guarded,),
    ))

    assert registry.match("Центарот за управување со кризи објави предупредување.", language="mk")
    assert not registry.match("Трговски центарот понуди попуст.", language="mk")
    assert not registry.match("Центарот денес работи подолго.", language="mk")


def test_review_only_alias_is_extracted_but_not_publishable():
    review_only = AliasRule.from_config({"value": "Али", "publishable": False})
    registry = _registry(RegistryEntity(
        name="Али Ахмети",
        canonical_name=canonicalize("Али Ахмети"),
        entity_type="person",
        aliases=(review_only,),
    ))
    extractor = EntityExtractor.__new__(EntityExtractor)
    extractor._languages = ["mk"]
    extractor._registry = registry
    extractor._lexicon = list(registry.entities)
    extractor._nlp_models = {}

    result = extractor.extract("Али даде изјава пред присутните новинари.", language="mk")

    assert len(result.entities) == 1
    assert result.entities[0].name == "Али Ахмети"
    assert result.entities[0].publishable is False
    assert result.entities[0].decision_reasons == ["validated_registry_alias"]


def test_registry_extraction_works_without_statistical_model():
    registry = EntityRegistry.load(
        Path(__file__).resolve().parents[1] / "config" / "entities" / "north_macedonia.yaml"
    )
    extractor = EntityExtractor.__new__(EntityExtractor)
    extractor._languages = ["mk"]
    extractor._registry = registry
    extractor._lexicon = list(registry.entities)
    extractor._nlp_models = {}

    result = extractor.extract(
        "Христијан Мицкоски разговараше со Венко Филипче во Скопје.",
        language="mk",
    )

    assert {entity.name for entity in result.entities} == {
        "Христијан Мицкоски",
        "Венко Филипче",
        "Скопје",
    }
    assert all(entity.publishable for entity in result.entities)


def test_unreviewed_substrings_are_never_merged_automatically():
    candidates = {
        "али": {"name": "Али", "entity_type": "person"},
        "али ахмети": {"name": "Али Ахмети", "entity_type": "person"},
    }

    resolved = EntityExtractor._merge_similar(candidates)

    assert set(resolved) == {"али", "али ахмети"}


def test_acronym_aliases_are_case_sensitive_to_avoid_common_words():
    registry = EntityRegistry.load(
        Path(__file__).resolve().parents[1] / "config" / "entities" / "north_macedonia.yaml"
    )

    # Both sentences carry party vocabulary, so the only thing left to
    # separate them is the capitals. ЗНАМ also has to be in a piece about
    # politics now, and a fixture without that would pass whatever the
    # casing rule did.
    lower_names = {match.entity.name for match in registry.match(
        "Пратеникот рече: јас знам дека тој сад не е институција.", language="mk"
    )}
    upper_names = {match.entity.name for match in registry.match(
        "Пратеникот ЗНАМ разговараше со претставници на САД.", language="mk"
    )}

    assert "ЗНАМ" not in lower_names
    assert "САД" not in lower_names
    assert {"ЗНАМ", "САД"} <= upper_names


def test_non_acronym_aliases_remain_case_insensitive():
    registry = _registry(_entity("Христијан Мицкоски", "person", "Мицкоски"))

    matches = registry.match("мицкоски одговори на прашањето.", language="mk")

    assert [match.entity.name for match in matches] == ["Христијан Мицкоски"]


# --------------------------------------------------------------------------
# A surname is not a name
#
# A bare surname is the alias the press actually writes, and it is also the
# alias that belongs to everybody in the country who has that surname. Run
# over 52,264 articles of Macedonian law -- a corpus that barely names anyone
# -- 18 of 108 generated MP surnames matched a different real person: Киро
# Цеков rather than Миле Цеков, Атанас Попов rather than Сергеј Попов. The
# match carried confidence 1.0 and provenance "curated_lexicon", so nothing
# downstream could tell it from a full-name match.
#
# `requires_any_in_document` is the fix: the surname may fire only inside a
# piece that also names the person in full, which is how the mention got
# there in the first place.
# --------------------------------------------------------------------------

def _guarded_registry():
    return EntityRegistry.from_data({
        "country_code": "mk",
        "entities": [{
            "name": "Миле Цеков",
            "type": "person",
            "aliases": [
                {"value": "Цеков", "requires_any_in_document": ["Миле Цеков"]},
            ],
        }],
    })


def test_a_guarded_surname_stays_silent_without_the_full_name():
    registry = _guarded_registry()
    matches = registry.match("Нивата на Киро Цеков граничи со патот.")
    assert matches == []


def test_a_guarded_surname_fires_once_the_piece_names_the_person():
    registry = _guarded_registry()
    text = "Миле Цеков го претстави предлогот. Цеков рече дека рокот е краток."
    matched = [m.text for m in registry.match(text)]
    assert matched == ["Миле Цеков", "Цеков"]


def test_the_full_name_may_appear_anywhere_in_the_piece():
    """The guard reads the whole document, not the sentence.

    The point of the alias is the second mention, which by definition sits in
    a different sentence from the first. A sentence-scoped guard would refuse
    exactly the case it exists to allow.
    """
    registry = _guarded_registry()
    text = "Миле Цеков поднесе амандман.\n\n" + ("Текст. " * 50) + "\n\nЦеков потоа се повлече."
    assert [m.text for m in registry.match(text)][-1] == "Цеков"


def test_a_guarded_alias_refuses_a_caller_that_passes_no_document():
    """No evidence is a reason to stay silent, not a reason to wave it through.

    `allows` is reachable without the article text. Defaulting to a match
    there would turn every guard off for any caller that forgot the argument,
    and the failure would be invisible: a confident wrong attribution.
    """
    alias = AliasRule.from_config(
        {"value": "Цеков", "requires_any_in_document": ["Миле Цеков"]}
    )
    assert alias.allows("Цеков рече", "mk") is False
    assert alias.allows("Цеков рече", "mk", document=canonicalize("Миле Цеков рече")) is True


def test_an_unguarded_alias_is_unaffected_by_the_document():
    alias = AliasRule.from_config("Цеков")
    assert alias.allows("Цеков рече", "mk") is True


def test_a_hyphenated_name_counts_as_the_words_it_contains():
    """"Адили-Емини" is two words, and so is its transliteration.

    Anything deciding whether one name is a part of another has to split it
    the way the matcher does. Counting whitespace calls the Cyrillic form one
    word and the Latin form two, which gets the comparison backwards and lets
    a partial name through unguarded -- which is how "Adili Emini" shipped
    bare on the first attempt.
    """
    assert name_tokens("Ваљбона Адили-Емини") == ("ваљбона", "адили", "емини")
    assert name_tokens("Адили-Емини") == ("адили", "емини")
    assert name_tokens("Adili Emini") == ("adili", "emini")


class TestTheAlbanianLetters:
    """ç and ë are spellings of names the registry already holds.

    The search layer folds them and says why: ç is the sound Macedonian
    writes ч and transliterates "ch", so Filipçe and Filipche are one
    name. The registry had its own canonicaliser, which did not, and so
    matched nobody the Albanian press spells with a cedilla. Two of the
    seven Albanian attackers the attack eval could not put a name to
    were Venko Filipçe, whose record the registry has held all along.
    """

    @staticmethod
    def _registry():
        from pathlib import Path
        from src.processing.entity_registry import EntityRegistry
        return EntityRegistry.load(
            Path(__file__).resolve().parent.parent
            / "config" / "entities" / "north_macedonia.yaml"
        )

    def test_a_cedilla_spelling_finds_the_cyrillic_record(self):
        matches = self._registry().match(
            "Filipçe akuzon Mickoskin për dështime ekonomike", language="sq",
        )
        assert [match.entity.name for match in matches] == ["Венко Филипче"]

    def test_the_transliteration_still_matches(self):
        matches = self._registry().match(
            "Venko Filipche on the budget", language="en",
        )
        assert [match.entity.name for match in matches] == ["Венко Филипче"]

    def test_the_cyrillic_name_still_matches(self):
        matches = self._registry().match(
            "Филипче до Мицкоски за Алта банка", language="mk",
        )
        assert "Венко Филипче" in [match.entity.name for match in matches]

    def test_the_two_spellings_share_one_identity(self):
        from src.processing.entity_registry import canonicalize
        assert canonicalize("Filipçe") == canonicalize("Filipche")
        assert canonicalize("Zëndeli") == canonicalize("Zendeli")

    def test_folding_does_not_merge_names_that_differ(self):
        from src.processing.entity_registry import canonicalize
        assert canonicalize("Filipçe") != canonicalize("Filipce")

    def test_the_noise_table_is_stored_in_the_form_it_is_read_in(self):
        """A lookup table written in one normalisation and read in another.

        `is_explicit_noise` canonicalises what it is asked about, so the
        table has to hold canonical forms. It held the Albanian
        spellings, and stopped matching any of them the moment
        canonicalising learned to fold ç and ë.
        """
        from src.processing.entities import EntityExtractor
        from src.processing.entity_registry import canonicalize
        unfolded = [
            value for value in EntityExtractor.EXPLICIT_NOISE_NAMES
            if canonicalize(value) != value
        ]
        assert not unfolded, unfolded
        assert EntityExtractor.is_explicit_noise("Një")


class TestTheOfficeHoldersAddedOn28November:
    """Names the corpus used constantly and the registry did not hold.

    Of 134 curated people, 38 were named in the 26 November corpus. The
    sitting interior minister was not one of them. Each entry here was
    written from a sentence in that corpus rather than from memory, and
    each Latin spelling is one the corpus uses where it uses one.
    """

    @staticmethod
    def _registry():
        from pathlib import Path
        from src.processing.entity_registry import EntityRegistry
        return EntityRegistry.load(
            Path(__file__).resolve().parent.parent
            / "config" / "entities" / "north_macedonia.yaml"
        )

    @pytest.mark.parametrize("sentence,expected", [
        ("министерот за внатрешни работи Панче Тошковски најави", "Панче Тошковски"),
        ("Вицепремиерот и министер за транспорт Александар Николоски",
         "Александар Николоски"),
        ("Министерот за економија и труд, Бесар Дурмиши, најави", "Бесар Дурмиши"),
        ("Министерот за здравство Сашо Клековски во Собранието", "Сашо Клековски"),
        ("претседателот на ССМ, Слободан Трендафилов", "Слободан Трендафилов"),
        ("изјави денеска Марија Митева, портпаролка на Владата", "Марија Митева"),
        ("рече Анастасија Павловска од Движењето", "Анастасија Павловска"),
    ])
    def test_the_office_holder_is_found(self, sentence, expected):
        names = [match.entity.name for match in self._registry().match(sentence, language="mk")]
        assert expected in names

    def test_a_mixed_script_spelling_gets_no_alias_of_its_own(self):
        """`Tошковски`: Latin T, Cyrillic rest, 48 times in this corpus.

        A publisher's keyboard, not a second person -- and not
        something an alias can fix. Guarded by the full name, as every
        surname here must be, such an alias only fires in a document
        where the full Cyrillic name has already matched. It was added,
        then removed when reverting it changed no outcome. Mixed script
        belongs in the canonicaliser, like ç and ë, not in an entry per
        name.
        """
        registry = self._registry()
        headline_only = registry.match("Tошковски: Видео повици со МВР", language="mk")
        assert "Панче Тошковски" not in [match.entity.name for match in headline_only]
        with_the_body = registry.match(
            "Tошковски: Видео повици со МВР. "
            "Ова го соопшти министерот за внатрешни работи Панче Тошковски.",
            language="mk",
        )
        assert "Панче Тошковски" in [match.entity.name for match in with_the_body]

    def test_a_surname_alone_names_nobody(self):
        """The registry's own rule, which this curation had to learn.

        A match carries confidence 1.0 and provenance "curated_lexicon",
        and nothing downstream separates a full name from a surname. The
        repo measured 18 of 108 generated surnames landing on a
        different real person, so a surname added after that generator
        has to be earned by the full name appearing in the document.
        """
        for surname in ("Тошковски", "Дурмиши", "Клековски", "Митева", "Трендафилов"):
            names = [
                match.entity.name
                for match in self._registry().match(f"{surname} изјави нешто.", language="mk")
            ]
            assert names == [], (surname, names)

    def test_the_other_nikoloski_is_not_the_deputy_prime_minister(self):
        """This corpus names Лукан Николоски too, and the registry
        already holds a Љупчо Николовски who is somebody else again."""
        names = [
            match.entity.name
            for match in self._registry().match("Лукан Николоски од Прилеп", language="mk")
        ]
        assert "Александар Николоски" not in names

    def test_the_surname_pavlovska_names_nobody(self):
        """Нела, Анастасија and Тадеа Павловска are all in this corpus.

        A surname reaching three people is a wrong name waiting to be
        printed beside an accusation, so the entry carries no bare
        surname at all.
        """
        names = [
            match.entity.name
            for match in self._registry().match("Нела Павловска за весникот", language="mk")
        ]
        assert "Анастасија Павловска" not in names

    def test_a_network_writes_itself_two_ways_and_is_one_entity(self):
        registry = self._registry()
        for sentence, language in (
            ("реакциите на Мрежата за заштита од дискриминација", "mk"),
            ("thonë nga Rrjeti për Mbrojtje nga Diskriminimi", "sq"),
            ("Rrjeti për Mbrojtjen nga Diskriminimi e ka kritikuar", "sq"),
        ):
            names = [match.entity.name for match in registry.match(sentence, language=language)]
            assert "Мрежа за заштита од дискриминација" in names, sentence

    def test_an_initiative_is_found_under_either_language(self):
        registry = self._registry()
        for sentence, language in (
            ("Иницијативата „Ниту една повеќе“ организираше марш", "mk"),
            ("Nisma “Asnjë më shumë” u bën thirrje qytetarëve", "sq"),
        ):
            names = [match.entity.name for match in registry.match(sentence, language=language)]
            assert "Ниту една повеќе" in names, sentence

    def test_private_people_are_not_in_the_registry(self):
        """A columnist who writes that he is not in politics, and a
        mayor's brother posting on social media.

        Both are attackers the attack eval cannot reach, and both stay
        out: a registry entry is a name this product is willing to
        print beside an accusation, and neither holds an office.
        """
        registry = self._registry()
        for sentence in (
            "Shkruan: Armend Nuhiu, nuk jam person aktiv në politikë",
            "Ferat Beqiri shpërthen ndaj VLEN-it",
            "Безбедносниот аналитичар Владо Јовановски гостуваше во поткастот",
        ):
            people = [
                match.entity.name for match in registry.match(sentence, language="sq")
                if match.entity.entity_type == "person"
            ]
            assert people == [], (sentence, people)
