# -*- coding: utf-8 -*-
"""What `analyze_attack_text` must not get wrong about who attacked whom.

Every case here is a sentence from the corpus, or a minimal version of one,
and each guards a defect that `evals/attack_relations` measured rather than
one somebody imagined. The eval numbers themselves are in that directory's
README; these are the properties that must hold whatever the numbers are.
"""

import json
from pathlib import Path

import pytest

from src.processing.attack_analysis import (
    EPITHET_STEMS,
    analyze_attack_text,
    attack_markers,
)

EVALS = Path(__file__).resolve().parent.parent / "evals" / "attack_relations"


def analyse(content, target, aliases=(), candidates=(), title=""):
    return analyze_attack_text(
        title=title,
        content=content,
        target=target,
        target_aliases=aliases,
        candidate_attackers=candidates,
    )


class TestWhatCountsAsAnAttackWord:
    def test_the_prosecutors_office_is_not_a_verb(self):
        """`обвинителство` starts with `обвини` and accuses nobody.

        Before the word-boundary rule this one noun made every article
        naming the Public Prosecutor's Office carry an "explicit attack
        verb" -- a third of everything the extractor reported on the eval
        set, including a sentence about collective agreements.
        """
        sentence = (
            "Мицкоски истакна дека обврските, вклучително колективните договори "
            "во здравството, судството и обвинителството, ќе бидат реализирани."
        )
        assert attack_markers(sentence) == []
        detail = analyse(sentence, "Христијан Мицкоски", ["Мицкоски"])
        assert detail["is_attack"] is False
        assert detail["unattributed_attack"] is False

    def test_the_verb_is_still_found_when_the_office_is_in_the_same_text(self):
        """The blocklist must not swallow a real accusation beside it."""
        sentence = (
            "Обвинителството отвори истрага, а Филипче го обвини Мицкоски за злоупотреба."
        )
        assert [word for _, word, _ in attack_markers(sentence)] == ["обвини"]

    @pytest.mark.parametrize(
        "sentence,target,aliases",
        [
            # 78 times in the 1,578-article corpus this eval was drawn
            # from, and every one of them a sum of money.
            ("Buxheti i Qeverisë së Mickoskit është 5 miliardë euro këtë vit.",
             "Христијан Мицкоски", ["Mickoski", "Mickoskit"]),
            # „лаж“ is inside a surname, a beach and a verb meaning to soften.
            ("Пратеникот Блажевски рече дека Владата ќе ја ублажи кризата.",
             "Влада на Република Северна Македонија", ["Владата"]),
        ],
    )
    def test_a_stem_inside_another_word_is_not_an_attack(self, sentence, target, aliases):
        """Stems are only safe to keep short if they match at a boundary.

        „liar“ lives inside „miliardë“ and „лаж“ inside „Блажевски“,
        „плажата“ and „ублажи“.
        """
        assert attack_markers(sentence) == []
        assert analyse(sentence, target, aliases)["unattributed_attack"] is False

    @pytest.mark.parametrize(
        "sentence,expected",
        [
            ("Пратениците го обвинија Мицкоски за злоупотреба", "обвинија"),
            ("Опозицијата го обвинил премиерот Мицкоски", "обвинил"),
            ("Филипче остро го критикуваше Мицкоски", "критикуваше"),
            ("Rrjeti e ka kritikuar Gashin për vonesën", "kritikuar"),
            ("Beqiri po i akuzuar përfaqësuesit e VLEN-it", "akuzuar"),
        ],
    )
    def test_inflections_are_found(self, sentence, expected):
        """A list of surface forms is a list of the ones somebody thought of.

        Macedonian and Albanian inflect for person, tense and voice; the
        eval set is full of forms the old list did not carry.
        """
        assert [word for _, word, _ in attack_markers(sentence)] == [expected]


class TestDirection:
    def test_the_party_holding_the_press_conference_was_not_attacked(self):
        """The defect that matters most: telling a client the opposite.

        One article, two watchlist items. СДСМ accused the government; a
        client watching СДСМ used to be told СДСМ had been attacked.
        """
        sentence = (
            "На прес-конференција, Панче Милевски од Комисијата за спорт на СДСМ "
            "обвини дека Владата предводена од ВМРО-ДПМНЕ ја намалува поддршката за спортот."
        )
        accusing = analyse(sentence, "СДСМ", candidates=["ВМРО-ДПМНЕ"])
        assert accusing["is_attack"] is False
        assert accusing["unattributed_attack"] is False
        assert "target_is_the_one_accusing" in accusing["extraction_basis"]

        attacked = analyse(sentence, "ВМРО-ДПМНЕ", candidates=["СДСМ"])
        assert attacked["is_attack"] is True
        assert attacked["attacker"] == "СДСМ"

    def test_a_passive_sentence_still_names_the_attacker(self):
        """„Х беше обвинет од Y“ puts the target before the verb too.

        The direction test is positional, so without the passive cue it
        would read the victim of a passive construction as the accuser.
        """
        sentence = "Мицкоски беше обвинет од Филипче за злоупотреба на положбата."
        detail = analyse(sentence, "Христијан Мицкоски", ["Мицкоски"], ["Венко Филипче", "Филипче"])
        assert detail["is_attack"] is True
        assert detail["attacker"] == "Филипче"

    def test_a_reflexive_passive_is_not_the_target_speaking(self):
        """„Мицкоски се обвинува“ -- he is the one being accused.

        The verb is not a participle here, so only the cue in front of it
        tells the two readings apart.
        """
        detail = analyse("Мицкоски се обвинува за злоупотреба на службената положба.",
                         "Христијан Мицкоски", ["Мицкоски"])
        assert detail["unattributed_attack"] is True

    def test_a_participle_in_apposition_is_not_the_target_speaking(self):
        """„Мицкоски, обвинет за злоупотреба, одговори“ -- no cue word
        stands between the name and the verb, only a comma."""
        detail = analyse("Мицкоски, обвинет за злоупотреба, денеска одговори на прашањата.",
                         "Христијан Мицкоски", ["Мицкоски"])
        assert detail["unattributed_attack"] is True

    def test_somebody_named_between_the_target_and_the_verb_wins(self):
        sentence = "Мицкоски рече дека Филипче го обвини Заев за предавство."
        detail = analyse(sentence, "Христијан Мицкоски", ["Мицкоски"], ["Филипче", "Заев"])
        assert detail["attacker"] == "Филипче"


class TestInsults:
    def test_an_insult_is_an_attack(self):
        """Parliamentary exchanges here are conducted in nouns."""
        sentence = "Премиерот Христијан Мицкоски е лажго и манипулатор, рече опозицијата."
        detail = analyse(sentence, "Христијан Мицкоски", ["Мицкоски"])
        assert detail["unattributed_attack"] is True
        assert "insult_naming_the_target" in detail["extraction_basis"]

    def test_an_insult_names_nobody(self):
        """There is no subject position in front of an insult.

        On the eval set the nearest name before an epithet was as often
        the person being talked about as the person talking: „заевизмот
        како начин на водење на СДСМ ... трчи-лажи“ named СДСМ as the
        attacker of Zaev, out of a column that attacks both.
        """
        sentence = (
            "Кога би требало да го опишам заевизмот како начин на водење на СДСМ "
            "и државата, не ми паѓа посоодветна кованица од „трчи-лажи“."
        )
        detail = analyse(sentence, "Зоран Заев", ["Заев"], ["СДСМ"])
        assert detail["unattributed_attack"] is True
        assert detail["attacker"] is None

    def test_the_insult_list_carries_no_crime_vocabulary(self):
        """Otherwise every police report is an attack on the police."""
        for stem in EPITHET_STEMS:
            assert stem not in {"криминал", "крим", "korrupsion", "krim"}
        blotter = (
            "МВР соопшти дека е уапсено лице за кривично дело и дека продолжува "
            "борбата против организираниот криминал."
        )
        assert analyse(blotter, "МВР")["unattributed_attack"] is False


class TestTheEvalSet:
    @pytest.mark.parametrize("name", ["batch_random", "batch_lexicon"])
    def test_every_pair_is_labelled(self, name):
        rows = _rows(name)
        assert rows, f"{name} is empty"
        assert all(row["annotation"]["attack"] is not None for row in rows)

    @pytest.mark.parametrize("name", ["batch_random", "batch_lexicon"])
    def test_an_attack_carries_its_sentence(self, name):
        for row in _rows(name):
            if row["annotation"]["attack"]:
                assert row["annotation"]["evidence"], row["record_id"]

    @pytest.mark.parametrize("name", ["batch_random", "batch_lexicon"])
    def test_a_named_attacker_is_named(self, name):
        """`attacker_named_in_text` and `attacker` have to agree.

        They are two ways of saying one thing, which is how they drift.
        """
        for row in _rows(name):
            annotation = row["annotation"]
            if annotation["attack"] and annotation["attacker_named_in_text"]:
                assert annotation["attacker"], row["record_id"]
            if annotation["attack"] and annotation["attacker_named_in_text"] is False:
                assert annotation["attacker"] in (None, "opozita"), row["record_id"]

    def test_the_two_batches_do_not_share_a_pair(self):
        """Both frames are drawn from one corpus; an overlap would be
        labelled twice and counted twice."""
        random_ids = {row["record_id"] for row in _rows("batch_random")}
        lexicon_ids = {row["record_id"] for row in _rows("batch_lexicon")}
        assert random_ids.isdisjoint(lexicon_ids)

    def test_the_lexicon_is_not_the_extractors_own_list(self):
        """Enriching with the list under test would let the extractor
        choose the sample it is scored on."""
        import yaml

        from src.processing.attack_analysis import ATTACK_STEMS

        stems = set(yaml.safe_load((EVALS / "lexicon.yaml").read_text(encoding="utf-8"))["stems"])
        assert not stems.issubset(set(ATTACK_STEMS))
        assert len(stems) > len(ATTACK_STEMS)


def _rows(name):
    path = EVALS / f"{name}.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


class TestWhatProductionHandsTheAnalyzer:
    """`_attack_detail_for_article` decides which names can be attributed."""

    @staticmethod
    def _detail(content, target_name, attacker_entity, target_aliases=()):
        from src.api.main import _attack_detail_for_article
        from src.models.database import (
            Article,
            ClientWatchlistItem,
            Entity,
            EntityMention,
            EntityStatus,
            EntityType,
        )

        target = Entity(
            name=target_name,
            canonical_name=target_name.casefold(),
            entity_type=EntityType.PERSON,
            status=EntityStatus.APPROVED,
            metadata_json={"aliases": list(target_aliases)},
        )
        article = Article(title="", content=content, url="https://example.test/a")
        article.entity_mentions = [EntityMention(entity=attacker_entity)]
        item = ClientWatchlistItem(label=target_name, value=target_name, entity=target)
        return _attack_detail_for_article(item, article)

    def test_an_albanian_article_can_name_a_cyrillic_entity(self):
        """The registry is Cyrillic; a quarter of the press is not.

        Measured before this: not one attacker named in ten Albanian
        attacks, because "Венко Филипче" does not occur in a sentence
        that says "Filipçe".
        """
        from src.models.database import Entity, EntityStatus, EntityType

        attacker = Entity(
            name="Венко Филипче",
            canonical_name="венко филипче",
            entity_type=EntityType.PERSON,
            status=EntityStatus.APPROVED,
            metadata_json={"aliases": ["Filipçe", "Filipce"]},
        )
        detail = self._detail(
            "Filipçe e akuzoi Mickoskin se qeveria po rrezikon paratë e qytetarëve.",
            "Христијан Мицкоски",
            attacker,
            target_aliases=["Mickoski", "Mickoskin"],
        )
        assert detail["is_attack"] is True
        # The client is shown the entity, not the spelling that matched.
        assert detail["attacker"] == "Венко Филипче"

    def test_a_lower_case_alias_is_not_a_name_to_put_on_an_accusation(self):
        """„влада“ matches the Government and is not anybody's name."""
        from src.models.database import Entity, EntityStatus, EntityType

        government = Entity(
            name="Влада на Република Северна Македонија",
            canonical_name="влада на република северна македонија",
            entity_type=EntityType.ORGANIZATION,
            status=EntityStatus.APPROVED,
            metadata_json={"aliases": ["Владата", "влада"]},
        )
        detail = self._detail(
            "Според извештајот, вашата влада го обвини Мицкоски за злоупотреба.",
            "Христијан Мицкоски",
            government,
            target_aliases=["Мицкоски"],
        )
        assert detail["unattributed_attack"] is True
        assert detail["attacker"] is None


class TestAnAccusationSomebodyIsAnswering:
    """A noun of accusation, with a rejection in front of it.

    "Filipçe ka refuzuar akuzat se partinë e drejton nën ndikimin e
    Zaev" is Filipçe rejecting an accusation. The analyzer read it as
    Filipçe making one against Zaev -- the nearest name before the
    word, which is how a verb is attributed and not how a noun is. It
    only became visible once the registry's Albanian fold made Filipçe
    a candidate at all; before that the sentence named nobody because
    nobody was on offer.
    """

    def test_a_rejected_accusation_names_nobody(self):
        detail = analyse(
            "Filipçe ka refuzuar akuzat se partinë e drejton nën ndikimin e Zaev.",
            target="Зоран Заев",
            aliases=("Zaev",),
            candidates=("Venko Filipçe", "Filipçe"),
        )
        assert detail["attacker"] is None

    def test_it_is_still_an_attack_on_the_person_it_was_made_against(self):
        """The accusation happened; only its author is unavailable.

        Same rule as an insult: somebody said this about them, and the
        sentence does not say who.
        """
        detail = analyse(
            "Filipçe ka refuzuar akuzat se partinë e drejton nën ndikimin e Zaev.",
            target="Зоран Заев",
            aliases=("Zaev",),
            candidates=("Venko Filipçe", "Filipçe"),
        )
        assert detail["is_attack"] or detail["unattributed_attack"]

    def test_an_accusation_being_made_still_names_its_author(self):
        detail = analyse(
            "Filipçe akuzon Mickoskin për dështime ekonomike dhe borxhe.",
            target="Христијан Мицкоски",
            aliases=("Mickoskin", "Mickoski"),
            candidates=("Venko Filipçe", "Filipçe"),
        )
        assert detail["attacker"] in ("Venko Filipçe", "Filipçe")

    def test_a_named_critic_is_not_silenced_by_the_noun_alone(self):
        """Measured, not assumed.

        Treating every noun of accusation as unattributable cost three
        correct attributions on the eval set to remove one wrong one. A
        Macedonian genitive does name the author.
        """
        from src.processing.attack_analysis import attack_markers
        assert attack_markers("Критиката на СДСМ кон владата беше остра")[0][2] == "verb"

    def test_a_rejection_reported_after_the_accusation_does_not_disarm_it(self):
        """Who answered it later says nothing about who made it.

        The window is the accusation's own sentence, and only what
        stands before the word in it. An article that reports an
        accusation and then reports the denial still names the accuser.
        """
        from src.processing.attack_analysis import attack_markers
        markers = attack_markers(
            "Опозицијата ги изнесе обвинувањата против министерот. "
            "Министерот подоцна ги негираше."
        )
        assert markers[0][1] == "обвинувањата"
        assert markers[0][2] == "verb"
