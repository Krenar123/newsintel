# What seeding a demo turned up

Written 19 November 2026, while building demo coverage so the dashboards had
something to show. Three of these are defects, found only because nothing had
ever been ingested before and so nothing had ever been looked at. The first
two are fixed; the third is a design consequence worth knowing about.

## 1. A bad alert row hides every alert, silently — FIXED 19 November 2026

My first account of this was wrong and the reproduction corrected it. The
endpoint does not return 200 with an empty list. It returns **500**, raising
`LookupError: 'keyword' is not among the defined enum values`. The empty
screen came from somewhere else, and it took two defects to produce it:

1. **The API**: one unparseable row took the entire listing down. Every other
   alert in the table went with it.
2. **The browser**: that 500 arrived without CORS headers, so the fetch failed
   outright, and the Alerts view rendered `alerts.data ?? []` — which is the
   empty state. A client whose alerts were firing saw a page that reads
   exactly like having none configured.

The second one is what made it silent. An error the user can see is a bug; an
error that renders as "nothing is watching you" is the thing the ownership
rule was written to prevent.

The comment beside `_alert_belongs_to_user` worries about precisely this
outcome:

> an operator could set up watchlist alerts for an account, see them in their
> own list, and the client would open Alerts and find nothing — monitored,
> and not told.

The ownership rule was written carefully to prevent that. The same outcome
arrives anyway through a different door, because the endpoint swallows the
exception. A client whose alerts are firing would see an empty Alerts screen
and conclude nothing was wrong.

**The fix.** `_readable_alerts` loads rows one at a time, so a row nobody can
read costs only itself; the skipped ids are logged at error level and the
response carries `X-Unreadable-Alerts`. The Alerts view now has three states
instead of two — failed, loading, empty — and the active-alerts pill reads
"Not loaded" rather than "0 active", because counting a failure as zero tells
the same lie in miniature.

Verified end to end against the demo database with an unreadable row planted
beside two good ones: both good alerts render, and the server logs
`alert_rows_unreadable alert_ids=[5]`. Three mutations applied, three caught;
the first attempt at the view guard survived its mutation because it searched
the whole panel, where the pill also mentions `alerts.isError`, so it now
checks the list body alone.

## 2. A watchlist value is AND-ed across its words — FIXED 20 November 2026

`article_text_match` requires **every word** of a value to appear:

```python
conditions.append(and_(*[
    Article.search_text.ilike(f"%{token}%") for token in tokens
]))
```

The comment above it justifies this well for phrases — a topic of
"јавна набавка" should match "Јавната набавка", and requiring both words is
how that works across the two dialects.

But most values in `scripts/seed_demo_data.py` are **synonym lists**:

- `"оставка скандал одговорност напад критика"`
- `"економија цени плати инфлација животен стандард"`
- `"Софија Брисел Вашингтон НАТО ЕУ"`

Those match an article only if it contains *all five*. In practice: nothing.
`"Граѓански Фронт ГФ Gragjanski Front"` matched zero articles that say
"Граѓански Фронт" on every line, because no article also says "ГФ".

Nobody noticed because the articles table was empty.

### The field meant two things, not one

Reading every site that consumes a value turned up the larger half of this.
Two of them AND-ed its words; four tested the whole value as a literal
substring:

| site | what it did with the value |
| --- | --- |
| dashboard list, per-item view | AND-ed its words |
| admin readiness overview | literal substring |
| digest, "You follow …" | literal substring |
| risk score, matched-article ids | one SQL `LIKE %value%` |
| risk score, watchlist-article count | literal substring |
| attack timeline, target aliases | whole value as one alias |

So the same row answered the same question two ways. A phrase the dashboard
found in "Јавната набавка" was invisible to the risk score beside it — the
inflection the predicates module exists to explain. And the attack timeline
could never find its own target, so nothing a keyword item followed was ever
reported as an attack.

### What a value is now

A value lists alternatives separated by commas, semicolons, pipes or
newlines, and matching any one of them matches the item. Within an
alternative every word must appear, so a phrase stays a phrase. This is what
an `Alert` has always done with its `keywords` list; the watchlist was the
odd one out, which is why the product question answered itself.

A value containing no separator is one alternative, so every value written
before this behaves exactly as it did. `src/search/watchlist_matching.py`
holds the one definition, in SQL and in memory, and all six sites call it.

At most **8 alternatives** per item. The expansion downstream keeps 24
transliterated variants, so a longer list would lose its last alternatives
inside a query where nothing says so; a longer value is refused at creation
instead, and the message names the number written rather than the number
that would have been kept.

**Measured on the demo corpus** (21 articles, 16 synonym-list items across
six accounts): every one of the 16 matched **zero** articles before. Ten of
them match now, recovering 34 article matches; the remaining six name
subjects the demo articles genuinely do not cover. The Media Analyst account
went from a dashboard reading 0 to one reading 10 —
`docs/demo-screens/12-a-watchlist-that-matches.jpg`.

The disagreement between the two readings is not visible in that measurement,
because both readings returned zero for these values. It is pinned by test
instead, on a phrase: `test_the_risk_score_sees_an_inflected_phrase`.

Seventeen mutations applied across the fix, all caught. Two survived at first
and needed better guards: one because the digest case used a single word,
where substring and word-matching agree, and one because nothing tested the
cap itself.

### And the first real client could not have been created at all

Chasing this through `scripts/create_pilot_client.py` — the script
`docs/PILOT_OPERATIONS.md` tells the owner to run to onboard the first paying
client — turned up that it passes `aliases=item.get("aliases", [])` to
`ClientWatchlistItem`, which has no such column:

```
TypeError: 'aliases' is an invalid keyword argument for ClientWatchlistItem
```

The template invites that key, the docs tell you to use the script, and only
`validate_payload` was ever tested, so nothing caught it. The aliases are the
other names the same subject goes by, which is exactly what a value lists, so
they now fold into it.

## 3. Attack attribution needs the attacker to be a known entity

`analyze_attack_text` is strict on purpose — target, explicit attack verb and
a named attacker in one sentence — and it works. Fed the demo sentence
directly it returns `is_attack: True`, attacker `Елена Трајковска`,
confidence 0.75.

Through the pipeline it returns nothing, because `candidate_attackers` comes
from entities extracted on the article, and the extractor only produced the
16 registry entities. All 16 are institutions and cities. The invented people
were not picked up at all, by the registry (they are not in it) or by the
multilingual NER model.

So attack attribution works for the 192 names in the curated registry and
quietly does not for anyone else. That is a reasonable design — precision
over recall is the stated posture — but it means **the registry is the
feature**, not a lookup table beside it, and a politician missing from it is
invisible to the product's headline capability rather than merely unlabelled.

It also means the demo understates the product: with real Macedonian
politicians the war room lights up, and with an invented cast it cannot.
