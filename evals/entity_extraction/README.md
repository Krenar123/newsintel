# Entity extraction eval

What this answers: **does an extraction model find the people,
organisations and places in a Macedonian news article better than the
local models do**, and what does it cost per article.

Until this existed the answer was an anecdote. `docs/DEMO_FINDINGS.md`
§3 measured four names by hand and found `xx_ent_wiki_sm` labelling
Мицкоски and Ковачевски as LOC and missing Јанкулоски entirely — enough
to know something was wrong, not enough to know whether a replacement
is better.

## What it measured, 26 November 2026

60 articles, 11 sources, Macedonian and Albanian, fetched through the
product's own ingestion and labelled from the text. 488 entities.

| arm | split | precision | recall | F1 | publishable precision | publishable recall |
|---|---|---|---|---|---|---|
| registry only | calibration (44) | 81.5% | 17.5% | 0.29 | 81.5% | 17.5% |
| registry only | holdout (16) | 77.3% | 15.2% | 0.25 | 77.3% | 15.2% |
| + local spaCy | calibration (44) | 50.7% | 45.2% | 0.48 | 81.5% | 17.5% |
| + local spaCy | holdout (16) | 51.8% | 38.4% | 0.44 | 77.3% | 15.2% |

**What ships today finds under half the named entities in an article
and is wrong about half of what it reports.** Adding the local models
to the curated registry roughly doubles recall and halves precision.
The publishable columns are identical across the two arms because every
spaCy discovery lands in the review queue: a client sees the registry's
answer either way, which is accurate about 8 names in 10 and finds
fewer than 2 in 10.

Where the local arm goes wrong, by kind (calibration):

| | precision | recall |
|---|---|---|
| person | 54.9% | 70.9% |
| location | 46.9% | 56.2% |
| organization | 53.6% | 23.1% |
| Macedonian | 58.6% | 47.9% |
| Albanian | 25.3% | 31.8% |

Three things to take from that:

1. **Organisations are the hole.** Recall 23%. Parties, ministries and
   institutions are what a political client is monitored against, and
   the pipeline misses three in four.
2. **Albanian is roughly half as good as Macedonian** on both measures.
   Portalb, Tetova Sot and Zhurnal are Albanian-language, and a quarter
   of the country reads in Albanian.
3. **The registry never names the wrong person** -- person precision is
   100% on the curated arm -- and finds 15% of them. The errors are
   entirely in what the models add.

The failures are the ones `docs/DEMO_FINDINGS.md` §3 found by hand,
now counted: `Таип Ердоган` as a person and `Ердоган` as an
organisation out of one sentence, `Фондација Метаморфозис` and
`Источна Европа` labelled as people, `Ligën` and `Kampionëve` as
separate places because spaCy cut `Ligën e Kampionëve` in half.

**The model arm has not been run.** No `AI_API_KEY` is configured on
this machine, so `--extractor llm` has never sent a request. The arm is
built, its parsing and admission rules are tested, and
`tests/test_entity_annotation_evaluation.py` runs it end to end against
a recorded response -- but no number for it is quoted anywhere, because
none has been measured. Running it is one command and costs a few
cents; see above.

## Running it

```bash
# What the product produces today: registry + the local spaCy models.
python scripts/evaluate_entity_annotations.py evals/entity_extraction/gold.jsonl \
  --split holdout --extractor local

# What it produced while no spaCy model was installed, for reference.
python scripts/evaluate_entity_annotations.py evals/entity_extraction/gold.jsonl \
  --split holdout --extractor registry

# With the extraction model. Needs AI_API_KEY. Responses are recorded
# into --cache, so every later run is free and reproducible.
python scripts/evaluate_entity_annotations.py evals/entity_extraction/gold.jsonl \
  --split holdout --extractor llm --cache evals/entity_extraction/responses

# Re-score recorded responses after changing a parsing or admission
# rule, without sending anything.
python scripts/evaluate_entity_annotations.py evals/entity_extraction/gold.jsonl \
  --split holdout --extractor llm --cache evals/entity_extraction/responses --offline
```

`--split calibration` is for looking at and tuning against.
`--split holdout` is the four-in-five/one-in-five split by article id —
**do not tune against holdout**, or the number stops meaning anything.

## How the labels were made

Each record holds an article's title and the first 2,500 characters of
its text, exactly as the pipeline sees them. The labeller reads that
text and lists every named person, organisation and place in it.

**The labeller was Claude (Opus 5), not a Macedonian speaker reviewing
the output.** Every record says so in `annotation.reviewer`. The labels
are good enough to rank two extractors against each other and are not
good enough to certify a production gate; a native speaker correcting
them is worth more than another hundred machine-labelled articles.
Corrections are welcome in place — change the record and set `reviewer`.

### What counts

- **person** — a named individual human being. Full name where the
  article gives one, surname alone where it does not. Never invent a
  first name the article does not contain.
- **organization** — a named party, ministry, institution, court,
  agency, company, media outlet, or international body.
- **location** — a named country, city, region, municipality or place.

A definite reference to a uniquely identifiable national institution
**does** count -- `Владата`, `Собранието`, `Qeveria`, `Kuvendi`, `МВР`.
In a Macedonian political article those name the Government, the
Assembly and the Interior Ministry as surely as the full title does,
and resolving them is a thing the product is supposed to do.

### What does not count

- A job title with no name: `министерот`, `ministri`.
- A reference to a body that is not uniquely identifiable: `опозицијата`,
  `партијата`, `судот`, a foreign ministry named only by description.
- A nationality or an adjective: `Албанците`, `македонскиот`. spaCy maps
  its NORP label to organisation, which is where a good deal of its
  false alarms come from; the labels do not follow it there.
- Dates, numbers, currencies, product names, laws, treaties, awards,
  ships, events, and @handles -- none of them are a person, an
  organisation or a place, and nothing downstream stores them.
- The furniture of a web page: share buttons (`Сподели`, `Facebook`,
  `Tweet`), the outlet name appended to a headline (`- 360 степени`,
  `appeared first on Fokus.mk`), a site's navigation tagline
  (`Lajme nga Maqedonia, Kosova, Bota`), and dateline credits.
  An outlet named in the body (`пренесува Ројтерс`, `shkruan Zhurnal`)
  **does** count -- it is a mention, not boilerplate.
- Photo captions and teaser headlines are **not** furniture. They are
  text the extractor reads and will produce entities from, so what they
  name is labelled.

### One entry per entity

An entity gets **one** label per article, in the fullest form the
article uses, even when the article also uses a shorter one. A person
called `Зијадин Села` and later just `Села` is one person. An
organisation written out and then abbreviated -- `Европска унија` /
`ЕУ`, `Kuvendi i Maqedonisë së Veriut` / `Kuvendi` -- is one
organisation. An extractor that emits both forms as two rows gets one
hit and one false alarm, which is the right signal: two rows for one
institution is a defect, and a reviewer has to work through both.

The same applies across scripts. Where an article carries a name in two
alphabets -- a Cyrillic body with an English photo caption -- the
dominant form is labelled. The scorer has no reliable transliteration
(the one in `src/search/normalization.py` turns `Трамп` into `tramp`,
not `Trump`), so an extractor that reports the other spelling is scored
as a false alarm. That is a known limitation of the measurement, not a
judgement about the extractor.

### Form

The name is written in its **base (nominative) form** where that form
appears in the article, and in the form the article uses where it does
not (Albanian `Kroacisë` when `Kroacia` is nowhere in the text). Macedonian
attaches the definite article as a suffix — `Собрание` becomes
`Собранието` — and which form an extractor emits is a habit, not a
judgement about the article. The scorer treats a name and the same name
with an article suffix as one entity (`same_entity` in
`scripts/evaluate_entity_annotations.py`), so neither extractor is
rewarded for matching the labeller's habit. Single-letter endings are
deliberately not stripped: `Петров` and `Петрова` are two people.

The scorer lets each label be claimed only once, so an extractor cannot
raise its recall by emitting two spellings of one name.

### Resolution, not spelling

Before comparing, both the label and the extractor's output are
resolved through the country registry
(`config/entities/north_macedonia.yaml`). `Владата` becomes the
Government, `Afrim Gashi` becomes Африм Гаши, `Македонија` becomes
Северна Македонија. Without this the measurement reports which spelling
the labeller happened to choose: the first run of this eval scored the
registry arm at 49% precision, and the two largest error classes were
`Македонија` against `Северна Македонија` and `Влада` against
`Влада на Република Северна Македонија` -- the same entity, counted
twice as wrong. Resolved, the same arm scores 82%.

The resolution is applied identically to every arm, and a name the
registry has never heard of -- which is most of what an extractor
discovers -- passes through untouched. The type is **not** resolved:
finding the right name and calling it the wrong kind of thing is the
most common failure the local models have here, and it stays visible.

## A defect this exposes, not yet fixed

Because the scorer forgives the article suffix and the database does
not, `Собрание` and `Собранието` are two rows in `entities` today, and
two entries in a review queue a human has to work through. The eval
measures extraction, so it is right for it to forgive this; the storage
layer is where it should be fixed, and it has not been.

## Two things to know about the files

**`responses/` is meant to be committed.** The recorded model responses
are what make a scored run reproducible and what let a change to the
parsing or admission rules be re-scored for nothing. They are small.

**`gold.jsonl` holds article excerpts from eleven Macedonian and
Albanian news sites** -- 1,800 characters each, with the source name
and the article URL. It is an internal evaluation corpus, not a
republication, and none of the eleven are among the three portals that
block AI crawlers by name (Kurir, Netpress, Lokalno -- see
`config/countries/north_macedonia.yaml`). The counsel brief should
cover holding article text for evaluation alongside the AI-crawler
question already on it.
