# What seeding a demo turned up

Written 19 November 2026, while building demo coverage so the dashboards had
something to show. Three of these are defects, found only because nothing had
ever been ingested before and so nothing had ever been looked at. All three
are now fixed, and the third one's first diagnosis here was wrong -- it is
corrected in place below.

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

## 3. Attack attribution needs the attacker to be a known entity — FIXED 21 November 2026

`analyze_attack_text` is strict on purpose — target, explicit attack verb and
a named attacker in one sentence — and it works. Fed the demo sentence
directly it returns `is_attack: True`, attacker `Елена Трајковска`,
confidence 0.75.

Through the pipeline it returned nothing, and the account I wrote here on 19
November was wrong about why. I said the multilingual NER model had not
picked the invented people up. **The model was never loaded.** Neither
`en_core_web_sm` nor `xx_ent_wiki_sm` was installed in this checkout — the
venv was rebuilt after the Python 3.12 incident and the models went with it —
so extraction had silently fallen back to the curated registry, and the only
trace was one log line per article. The Dockerfile does install both, so
production has them; a developer machine, or any deployment that loses them,
looks exactly like a healthy one.

### What the gate actually is

With the models installed, a discovered name is stored `needs_review` and
`candidate_attackers` is drawn from entities a client may be shown. So the
attacker is excluded until a reviewer approves the name. That gate is right,
and the model is the reason: `xx_ent_wiki_sm` on Macedonian returns
`Христијан Мицкоски` and `Димитар Ковачевски` as **locations**, misses
`Дарко Јанкулоски` entirely, and clips `Сања Доневска` to `Доневска`. Of the
eight names it found across the 21 demo articles, one was a party typed as a
person and one was a first name on its own. Publishing that unchecked would
be worse than publishing nothing.

### What was wrong was the silence

`if detail["is_attack"]` dropped everything that failed the naming rule. On
the seeded database that was **17 article and watchlist-item pairs where the
target and an explicit attack verb were in one sentence** — and every client
panel read zero. The political figure's screen said "No sourced risk reports
in the selected window." while an article accused them by name.

The information to say otherwise was already in the dict, in
`extraction_basis`, and thrown away.

### The fix

The naming rule is untouched and no unreviewed name is published. What
changed is that a finding the product made is now reported as the finding it
is:

- `analyze_attack_text` returns `unattributed_attack`, never true at the same
  time as `is_attack`, and keeps the sentence for it.
- `_attack_detail_for_article` counts — never lists — the candidate names that
  were excluded for want of review, and says which of the two reasons applies:
  `awaiting_review` or `no_name_found`. An operator can clear one of those and
  not the other.
- Both risk builders carry `unattributed_attack_count`, the findings, and
  `names_awaiting_review`.
- Severity treats an unattributed attack as something negative detected, so
  the "loud is not the same as bad" cap no longer applies to an item that was
  attacked, and such an item is never dropped as quiet. The score itself is
  unchanged.
- A rejected review now clears `unattributed_attack` too, or the finding an
  operator rejected would come back through the new door with only the name
  removed.
- The risk panel, the risk card pill, the snapshot tile and the attack
  timeline all say it. The timeline used to label these "mention", which is
  the one reading the sentence rules out.

On the demo accounts: 17 findings that were reported as nothing are now
reported, with 8 candidate names in the review queue behind them —
`docs/demo-screens/13-an-attack-we-will-not-name.jpg`.

Seventeen mutations applied, all caught. Four survived first, three of them
because the guard checked that a string appeared in a file rather than that
the branch holding it could be reached.

### And nothing said the model was missing

`/health/ready` now reports `entity_extraction`: which models are loadable,
which are missing, and the `spacy download` line that fixes it. It does not
gate readiness — a restart does not install a model, so a 503 would take a
working API offline and change nothing.

This matters more now than it did: with no model there are no candidate names
at all, so every finding is `no_name_found`, the review queue never fills, and
even the "waiting on a reviewer" answer is unavailable.

### What has not changed

The registry is still the feature. With real Macedonian politicians the war
room lights up on the 192 curated names; with an invented cast it reports
attacks it will not attribute, which is the honest answer and not the same as
silence.
