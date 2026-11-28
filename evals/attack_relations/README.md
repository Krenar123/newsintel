# Attack relation eval

What this answers: **when a Macedonian or Albanian outlet attacks the
person a client is watching, does the product notice, and when it puts a
name to the attacker, is it the right name.**

The second half is why this exists. Naming somebody as the author of an
accusation is the most consequential thing this product prints. Until
this set there was no number for it: `tests/fixtures/attack_understanding_mk.yaml`
holds six sentences, all written to the shape the extractor already
looks for, and `scripts/evaluate_attacks.py` reports how many of the six
pass. That is a unit test. It cannot tell anyone how often the product
is wrong about a real article.

## What it measured, 28 November 2026

130 (article, target) pairs, hand-labelled from the article text, drawn
from the 1,578-article corpus collected on 26 November across 37
outlets. The unit is a pair and not an article because one article is an
attack on one politician and a report about another, and the extractor
is asked the question once per watchlist item.

**38 of the 130 pairs carry an attack.** Weighted to the corpus that is
10% to 23% of all pairs (95% bootstrap), about 150 of 945.

| | as shipped on 28 Nov | after the fixes below |
|---|---|---|
| detection precision | 38% | **74%** |
| detection recall | 29% | **45%** |
| of the names it printed, right | 6 of 11 | **6 of 9** |
| named the wrong person | 2 | **1** |
| named somebody where there was no attack | 3 | **2** |

Precision and recall above are weighted to the corpus; on the 130
labelled pairs themselves the figures are 38%/47% before and 74%/74%
after. Both weightings are in the tool's output; see **How the set is
drawn** for why they differ.

**What that means in a sentence.** The product now notices about half
the attacks on a watched figure, three in four of the things it reports
are really attacks, and when it names an accuser it is right two times
in three. It is not safe to show a client a name without the sentence
beside it, and the product does not: the allegation travels with it.

## What was wrong, and what was fixed

Each of these was found by reading the failures, and each has a guard in
`tests/test_attack_relations.py` that was confirmed to fail when the fix
is reverted.

1. **`обвинителство` contains `обвини`.** The Public Prosecutor's Office
   spells the attack verb inside its own name, and the match was a plain
   substring, so every article naming it carried an "explicit attack
   verb" -- a third of everything reported on this set, including the
   sentence *"колективните договори во здравството, образованието,
   администрацијата, судството и обвинителството"*. Fixed with
   word-boundary matching plus a short list of words that start with an
   attack stem and accuse nobody.
2. **Stems, not surface forms.** The list held `обвини` and `обвинува`
   and not `обвинија`, `обвинил`, `обвинети`; `kritikoi` and `kritikon`
   and not `kritikuar`. Both languages inflect for person, tense and
   voice, and a list of whole words is a list of the few somebody
   thought of.
   Short stems are only safe at a word boundary, and the corpus says so:
   **`liar` lives inside `miliardë`, 78 times**, and `лаж` inside
   `Блажевски`, `плажата`, `влажни` and `ублажи`.
3. **Direction.** The extractor asked whether the target and an attack
   word share a sentence, never who was attacking whom. On one article
   in this set -- a СДСМ press conference accusing the government over
   sport funding -- a client watching СДСМ was told СДСМ had been
   attacked. The same defect fired when the Government announced
   something *"обвинувајќи одредени политички структури"*, and whenever
   a prime minister accused the opposition. Fixed with a positional
   test: the target is the last name before the verb, nobody stands
   between them, and the sentence is neither passive nor reflexive.
4. **Insults are not verbs.** Parliamentary exchanges here run on nouns
   -- *"Мицкоски е лажго и манипулатор"*, *"кодош и предавник"* -- and a
   rule waiting for a verb of accusing reads them as nothing happening.
   A short list of insults now counts as an attack. It carries no crime
   vocabulary on purpose; with `криминал` in it every police report
   would be an attack on the police.
5. **An insult names nobody.** There is no subject position in front of
   one. On this set the nearest name before an epithet was as often the
   subject being discussed as the person talking -- in a column
   attacking both Zaev and СДСМ it named СДСМ as Zaev's attacker. An
   insult may say that an attack happened; it may not say who made it.
6. **Passive sentences.** `X беше обвинет од Y` puts the attacker after
   the verb, where nothing looked.
7. **Candidate names in the wrong script.** The registry's canonical
   names are Cyrillic; an Albanian article writes `Filipçe`. The
   analyzer was handed canonical names only and searched for them as
   substrings, so in the Albanian press it could never attribute
   anything. It is now handed the spellings the article actually uses
   and maps the answer back to the entity's own name. Capitalised forms
   only: `влада` matches the Government too, and a common noun is not a
   name to put on an accusation -- offering lower-case forms cost a
   quarter of the attribution accuracy when it was measured.

## What is still wrong, and cannot be fixed this way

**Half the attacks in this corpus contain no attack word at all.** Of
the 38, ten are still missed, and all ten say it without a verb of
accusing or an insult:

- *"Владата досега не презема доволно конкретни и ефикасни мерки"*
- *"СДСМ нема некоја идеолошка платформа"*
- *"полицијата ја има една од главните улоги во фемицидите"*
- *"ВМРО-ДПМНЕ сиромаштијата ја претвори во пазарен производ"*
- *"VLEN-i është partner i dobët në Qeveri dhe i paaftë"*

Outside the attack-word vocabulary the extractor's recall on this set is
**zero**: 5 of 5 missed, and weighting says that stratum holds about
half the attacks in the corpus. No list of words reaches these. They are
the argument for the structured-extraction arm in
`src/processing/llm_entities.py`, which is built and has never been run.

**Albanian attribution is zero, and part of the reason was wrong.**
Ten attacks in Albanian, not one attacker named. This set recorded the
cause as "the registry does not hold these people". Checking it against
the registry on 28 November, two of the seven unreachable Albanian
attackers were **Venko Filipçe**, whose record the registry has held
all along -- under his Cyrillic name and a transliteration nobody
writes. The registry had its own canonicaliser and it did not fold the
Albanian letters, so `Filipçe` never matched `Filipche`. Folding them
(`src/processing/entity_registry.py`) took Albanian attacker
reachability from 2 of 9 to 4 of 9.

What remains is genuine: a civil-society network (Мрежа за заштита од
диск­риминација, and the same network in Albanian), a councillor, a
mayor's brother, "opozita" as a bare common noun -- and **Панче
Тошковски, the sitting interior minister, who is not in the curated
registry at all**. The oracle arm still shows the registry is the
larger half of the problem: handed the right name as a candidate,
attribution goes from 6 of 9 to 10 of 13.

**Target errors are counted here but are not this module's fault.** Of
the false positives that remain, several come from the registry matching
a foreign institution of the same kind -- Serbia's `Второто основно
јавно обвинителство` as the Macedonian prosecution, `хрватската влада`
and the Italian parliament as the Macedonian Government. Those belong to
`entity_registry.py`; they are left in the numbers because a client
would see them.

## What changed after the set was first scored

28 November, same day: two more fixes, measured on this set.

- **The registry's Albanian fold**, above. The set's
  `candidate_attackers` are an input the registry produces rather than
  a judgement somebody made, so freezing them at export time made the
  batches blind to the fix. `export_attack_annotation_batch.py
  --refresh-candidates <batch>` recomputes them and leaves every
  annotation and the stored text alone; on these two batches it changed
  3 records of 130, all Albanian, all gaining Filipçe. It is
  deterministic and idempotent on purpose: the first version
  iterated a set of surface forms, so a refresh that changed three
  records rewrote thirty-nine lines and the three were invisible
  among them.
- **An accusation somebody is answering is not one they are making.**
  With Filipçe finally a candidate, *"Filipçe ka refuzuar akuzat se
  partinë e drejton nën ndikimin e Zaev"* -- Filipçe rejecting an
  accusation -- was read as Filipçe accusing Zaev, because `akuzat` is
  a noun and the nearest name before a noun is not its author. A noun
  of accusation with a rejection in front of it in the same sentence
  now behaves like an insult: it says an attack happened, it does not
  say who made it.

  Treating *every* noun of accusation that way was tried first and cost
  three correct attributions to remove one wrong one -- a Macedonian
  genitive does name the author ("критиката на СДСМ кон владата"). The
  rule is narrowed to the answered case because the measurement said
  so, not because it sounded better.

| | before these two | after |
|---|---|---|
| detection precision | 74% | 72% |
| detection recall | 45% | 45% |
| of the names it printed, right | 6 of 10 (60%) | **6 of 9 (67%)** |
| Albanian attackers reachable at all | 2 of 9 | **4 of 9** |

### ...and then the registry was curated

Of the 134 people the registry held, 38 were named in this corpus, and
the sitting interior minister was not one of them. Seven office-holders
and named spokespeople and three organisations were added on 28
November, each written from a sentence in the corpus rather than from
memory. **Every surname among them is barred unless the full name appears in
the same document**, which is what `tests/test_registry_surname_guards.py`
requires of anything added after the MP generator: the repo measured
that generator's output over 52,264 legal articles and 18 of its 108
surnames landed on a different real person. This curation was written
with bare surnames first and the rule caught it. On real articles the
guard costs nothing -- reachability and attribution are identical
either way, because an article that uses a surname has already used the
full name. `Павловска` is not an alias at any strength, because this
corpus names three of them. One alias was added and then removed:
this corpus spells the interior minister `Tошковски` 48 times with
a Latin T, and an alias for it, guarded like the rest, can only
fire where the full Cyrillic name has already matched. Reverting it
changed no outcome, so it went. Mixed script belongs in the
canonicaliser, like ç and ë, not in an entry per name.

| | before curation | after |
|---|---|---|
| named attackers reachable, all | 21 of 32 | **27 of 32** |
| Macedonian | 17 of 23 | **21 of 23** |
| Albanian | 4 of 9 | **6 of 9** |
| of the names it printed, right | 6 of 9 (67%) | **7 of 10 (70%)** |
| named the wrong person | 1 | 1 |
| oracle arm, for comparison | 10 of 13 (77%) | 10 of 13 (77%) |

Detection is unchanged at 72% / 45%: a registry entry says who may be
named, not whether an attack happened. What it moved is the gap between
what the product can reach and what it could reach if handed the right
name -- 6 against 10 before, 7 against 10 after.

Five named attackers are still unreachable and four of those are
deliberate. **Marine Le Pen** is foreign, and this registry is domestic
by design. **"opozita"** is a common noun. **Ferat Beqiri** is a
mayor's brother posting on social media and **Armend Nuhiu** a
columnist who writes in the same piece that he is not in politics;
neither holds an office, and a registry entry is a name this product is
willing to print beside an accusation. The fifth, **Владо Јовановски**,
is a security analyst on a podcast, and `Јовановски` alone reaches an
actor and a footballer in this corpus.

The entity eval moved with it, on both splits and without being tuned
to either -- its gold was labelled before any of these people existed
in the registry:

| | calibration before | after | holdout before | after |
|---|---|---|---|---|
| registry precision | 81.5% | **82.4%** | 80.0% | **81.1%** |
| registry recall | 18.1% | **19.3%** | 19.4% | **20.8%** |
| local-model recall | 43.8% | **44.0%** | 42.4% | **43.1%** |

One scorer fix came out of this and is not a product change: a label
written from the text said `Rrjeti për Mbrojtjen nga Diskriminimi`
while the product printed `Мрежа за заштита од дискриминација`, the
name a client is shown for the same body. Comparing the strings called
that wrong, and would have scored every future registry improvement as
a regression. Both sides now resolve through the record's own
`candidate_canonical` map first.

The 6-of-10 column is the state after the registry fold and before the
answering rule: the fold made one more name available and the sentence
logic used it wrongly. Both numbers are honest and neither is the
morning's: as this set was first scored the figure was 6 of 9 with one
wrong person, and the two changes together return it there with one
fewer mechanical reason to miss an Albanian accuser.

## How the set is drawn

`scripts/export_attack_annotation_batch.py`. A pair is selected because
the article names a registry entity, **never because the extractor
already found something in it** -- sampling on the system's own output
would measure precision over its hits and recall only where recall was
already non-zero.

Attacks are rare enough (about one pair in eight) that a uniform sample
of a readable size holds too few of them, so the set is stratified:

| stratum | in the corpus | labelled | attacks found |
|---|---|---|---|
| target shares a sentence with an attack word (`lexicon.yaml`) | 176 of 945 | 74 | 33 |
| everything else | 769 of 945 | 56 | 5 |

`lexicon.yaml` is written from the language, not from the code under
test: stems rather than whole words, nouns as well as verbs, and broader
than `ATTACK_STEMS` on purpose. Enriching with the extractor's own list
would let it choose the sample it is scored on, and a test asserts it is
not a subset. It is an enrichment device and not a filter: it misses
five of the 38 attacks outright, which is exactly why the other stratum
is labelled too.

Corpus-level figures weight each stratum by its share of the 945 pairs.
The unweighted figures over-represent the attack-word stratum by about
four times, which is why recall reads higher there.

A fifth of the records, by a hash of the record id, are `holdout`. The
fixes above were read off the calibration half; on the holdout half
detection is 86%/100% and the three names printed are all right. Twenty
seven pairs is an anecdote, not a measurement -- it is there to catch
tuning to the set, and it did not.

## What the labels are, and what they are not

One annotator, labelling from the same text the extractor sees (title
plus the first 1,800 characters). An attack is a statement **in the
text** that accuses the target of wrongdoing, incompetence or bad faith,
insults them, threatens them, or demands they go. Three boundaries were
drawn and are recorded in each record's `notes`:

- The accused must be the target, named or directly addressed. A party
  named only as somebody's affiliation does not count, nor does criticism
  of "институциите" as a class.
- Direction matters: an article where the target does the accusing is
  not an attack on them.
- An accusation reported second-hand counts, and is flagged
  `reported_second_hand`: a column stating the opposition's line about
  VLEN in order to rebut it still puts that line in front of the reader.

Nobody has checked these labels against a second reader, and the
Macedonian and Albanian are Claude's. A disagreement rate between two
annotators is the obvious next measurement and is not in this number.

## Running it

```bash
python scripts/evaluate_attack_relations.py
```

```bash
python scripts/evaluate_attack_relations.py --split holdout --examples 5
```

`--arm registry` is what a client sees; `--arm oracle` adds the labelled
attacker to the candidates and separates "the sentence logic cannot find
the attacker" from "the registry never heard of them". `--language mk|sq`
and `--split calibration|holdout` narrow it.

## Extending it

The two frames take more pairs without re-labelling what is there:

```bash
DATABASE_URL=sqlite:///path/to.db python scripts/export_attack_annotation_batch.py --frame lexicon --limit 60 --exclude evals/attack_relations/batch_lexicon.jsonl
```

Label `annotation.attack` and, when somebody is named, `attacker` plus
any other wording that should also be accepted in `attacker_accepted`.
The schema is guarded by `tests/test_attack_relations.py::TestTheEvalSet`.

What would be worth adding, in order: more Albanian (17 pairs here is
too few to carry a language), a second annotator on a slice of what is
already labelled, and the same pairs scored against the Haiku extractor
once a key exists, which is the only arm that can reach the attacks with
no attack word in them.
