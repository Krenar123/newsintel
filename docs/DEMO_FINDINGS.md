# What seeding a demo turned up

Written 19 November 2026, while building demo coverage so the dashboards had
something to show. Three of these are defects, found only because nothing had
ever been ingested before and so nothing had ever been looked at.

## 1. A bad alert row hides every alert, silently

`GET /api/v1/alerts` returned **200 with an empty list** while the query was
raising `LookupError: 'keyword' is not among the defined enum values`. One
unparseable row and the client sees no alerts at all — not an error, not a
partial list. Nothing.

The comment beside `_alert_belongs_to_user` worries about precisely this
outcome:

> an operator could set up watchlist alerts for an account, see them in their
> own list, and the client would open Alerts and find nothing — monitored,
> and not told.

The ownership rule was written carefully to prevent that. The same outcome
arrives anyway through a different door, because the endpoint swallows the
exception. A client whose alerts are firing would see an empty Alerts screen
and conclude nothing was wrong.

Worth a guard test: an alert row that fails to deserialise must not be able
to empty the list.

## 2. A watchlist value is AND-ed across its words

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

The data model cannot tell a phrase from a synonym list, and the two want
opposite operators. Options, in rough order of honesty: a separator in the
value, an explicit `match_mode` column, or a UI that creates one item per
concept and never shows a free-text box where a list looks natural.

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
