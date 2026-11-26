# Product direction, 26 November 2026

Written after the owner's review of the demo. Six points were raised; each
gets a verdict, what already exists in the codebase for it, what to build,
and where the owner's framing should change. Numbers are grounded in the
code, measurements made in this repository, and the sources cited at the
end. Where a figure is an estimate it says so.

Read the summary first. The sections after it are the reasoning.

## Summary

| # | Owner's point | Verdict | What changes |
|---|---|---|---|
| 1 | The UI looks AI-generated | Agreed, and it is fixable by **removing** rather than restyling | One layout, warm-neutral palette, one accent, no eyebrow labels, three numbers not fourteen |
| 2 | One dashboard; features as paid add-ons; verify who the client is | Agreed on all three | Delete the five personas; entitlements table; a claim-and-verify step for acting *as* a figure |
| 3 | Deep, referenced intelligence (history, institutions, precedent, law) | The hard half is **data**, not AI | Roles/offices over time, event memory per entity, precedent search; replace spaCy with structured Haiku extraction |
| 4 | Facebook through the owner's own account | **No.** Not for ethics alone — it would be the least reliable part of the product | Client-granted Pages (full data, legal), logged-out public posts, nothing else |
| 5 | Weekly political summary on the basic tier | Yes, and it should also be the free marketing surface | One scheduled Sonnet job over the week's clusters |
| 6 | Pricing that doesn't lose money on AI | Ingestion AI is ~€2/day *total*; per-client AI is cents | The cost ceiling is not the model bill; it is operator time per political client |

The single most important correction: **the two expensive things are not AI
tokens.** They are (a) the entity and roles data that makes "check the
history on this institution" answerable at all, and (b) the human review that
makes an attack attribution safe to show a politician. Price for those.

---

## 1. The interface

### Why it reads as generated

From the screens captured on 19–21 November (`docs/demo-screens/`):

- **Every block has an uppercase eyebrow label** describing the block —
  NEWS INTELLIGENCE, PRIVATE WORKSPACE, COVERAGE WINDOW, PRESS SCOPE, RISK
  DECISIONS, VERIFICATION DESK. A reader does not need a caption telling
  them that the dashboard is a dashboard.
- **Four-tile KPI strips on every view**, with a number each (8 / 9 / 0 / 0).
  Two of the four were zero on every demo screen. A tile that is usually
  zero is noise with a border.
- **Pills everywhere**: "Press conference briefing", "Opponent/topic
  monitoring", "Narrative and source spread", "Evidence-first response
  packs" — four pills that are a feature list, not information about today.
- **A persona preamble** on each workspace ("Start from a topic, generate a
  fact-grounded briefing, verify claims, export the PDF, then copy talking
  points") plus a NEXT MOVE / SUCCESS SIGNAL / CAUTION sidecar. That is
  onboarding copy rendered permanently.
- **Everything is boxed.** Panel inside panel inside card, each with its own
  border and padding. Density without hierarchy.
- **Green as the primary accent** and a display font on headings, which is
  the default look of a generated admin template.

None of this is a colour problem. Recolouring it would produce the same
layout in terracotta.

### What to do instead

**Palette.** Warm neutral, one accent, semantic colours only for severity.
Claude's interface is the closest reference to what the owner described:
an off-white paper background (`#FAF9F5` range), near-black ink, a single
terracotta accent (`#D97757` range) used for the one primary action on a
screen, mid-greys for secondary text. ChatGPT is the same idea in cooler
greys. Either works; the discipline is one accent, not which one. Severity
keeps red/amber/green but only on the severity pill, nowhere else.

**Type.** One sans for everything (Inter or Geist; the current display font
goes). Headings differ by size and weight only. If a serif is wanted for the
warmth Claude has, use it for the brief's body text, not for UI chrome.

**Layout — the chat-first screen the owner described.** One screen, three
zones:

1. **A thin status line at the top**, one row, plain text: *"Tuesday 26
   November · 14 new mentions of Граѓански Фронт · 2 with attack language,
   speaker not established · weekly brief ready."* Three to five facts,
   each a link. No tiles.
2. **The conversation**, full width, exactly like Claude or ChatGPT: a
   message list with cited answers, and an input at the bottom. Suggested
   questions appear as plain text chips above the input, and only when the
   conversation is empty.
3. **A source rail on the right** (collapsible, hidden on phones): the
   articles the current answer cites, each with outlet, time, and a
   one-line extract. This is where the "sourced" promise becomes visible
   without being a panel.

Everything else — entity directory, story spread, alerts, cases, settings —
moves behind a left navigation that is a list of words, not icon tiles.

**Deletion list** (concrete, from `frontend/src/`):

- `clientWorkspaces.tsx` (1,800 lines): the five persona workspaces collapse
  into one. `PoliticalFigureWorkspace` and `ClientPersonaWorkspace` go;
  `clientTabItems` and `clientMetricLabels` go with them.
- Every `eyebrow=` prop on `Panel`.
- The `figure-snapshot-strip` and its equivalents on other views.
- The persona `primaryWorkflow` / NEXT MOVE / SUCCESS SIGNAL / CAUTION copy
  in `App.tsx`.
- The feature-list pill rows.

What stays: the citation rendering, the severity pill, the three-state
empty/loading/failed pattern added on 20 November, the "attack, speaker not
established" wording from 21 November. Those are the parts that are *about
the content*.

This is a rewrite of the client-facing frontend, not a restyle. It is also
the cheapest large change in this list, because it is mostly deletion, and
the backend endpoints it needs already exist.

---

## 2. One dashboard, paid features, and verifying who the client is

### One dashboard

Agreed, and the owner's reasoning is right: the product cannot afford five
front-ends that each need to be good. `docs/PRODUCT_VISION.md` says "each
client type should feel like a different product" — that sentence should be
retired. What survives of the persona idea is **a default set of
entitlements chosen at sign-up**, which is a configuration, not a layout.

The `ClientType` enum stays as a label (it drives wording — a journalist and
a party are told different things about the same article, and that logic in
`_recommended_action` is worth keeping). It stops driving layout.

### Features as add-ons

The current model is a `SubscriptionPlan` enum with limits hard-coded in
`_plan_limits`. That cannot express "political-figure monitoring is +€50 a
month" or "three free response drafts". Replace it with two tables:

```
client_entitlements
  client_id, feature, quantity, period (monthly|weekly|once),
  starts_at, ends_at, granted_by, note

feature_usage
  client_id, feature, period_start, used
```

`feature` is a short string: `watch_entity`, `response_draft`, `press_brief`,
`chat_question`, `weekly_brief`, `facebook_page`, `history_search`. An
entitlement with `quantity=3, period=once` is the free trial; one with
`quantity=-1, period=monthly, ends_at=…` is a paid month. `_enforce_plan_limit`
becomes `_consume(feature)` and the 402 it already raises carries the
upgrade offer. The existing plan enum maps onto a starter bundle of
entitlements at sign-up and otherwise stops mattering.

**Do not build self-serve billing yet.** Two reasons:

- Stripe does not onboard sellers based in North Macedonia as of the latest
  third-party checks (November 2026); the merchant-of-record services that
  do (Paddle, Lemon Squeezy) need verifying against their own country lists
  before anything is built on them. Sources at the end.
- The first paying clients are political parties and public figures. They
  pay by bank transfer against an invoice, and someone on this side will
  talk to each of them before they pay. An operator toggling an entitlement
  after a transfer arrives is the correct billing system for the first year.

So: entitlements now, operator-granted; a payment provider when there is a
client who wants to pay by card without talking to anyone.

### Verifying who the client is

Two different questions are tangled in the owner's note, and they have
different answers.

**Is the entity in the article really our client?** That is entity
resolution, and it is the work done on the registry on 19 November: full-name
requirements, context guards, zero wrong attributions across the three
entity types on the 52,000-article corpus. For a new client, onboarding
creates or claims a registry entity, and an operator approves it. This is
already the design and it is sound.

**Is the person who signed up really that politician?** This matters only
for features that *act as* the client: drafting a response in their name,
preparing their press conference, seeing attack intelligence framed as
"about you". Monitoring a public figure's coverage needs no verification —
the coverage is public and anyone may watch it; a party's opponent desk is
exactly that.

So the rule is: **anyone can watch anyone; only a verified account can be
someone.** Verification is manual for the foreseeable future — an email from
the party's or institution's own domain, or a phone call, or a letter on
headed paper — recorded on the client as `identity_verified_at`,
`verified_by`, `verification_note`. The response and press features check
it. No automated KYC; the volume will be tens of accounts, and the
political cost of getting one wrong is higher than an hour of someone's
time per client.

---

## 3. The intelligence: history, institutions, precedent, law

The owner's example: Izet Mexhiti is accused of something he did in an
institution; the product should know who worked there, whether something
similar happened before, what was done about it, and whether the accuser is
on solid ground. (Меџити is in the registry, with aliases.)

What exists today:

- Articles, summaries, 192 curated entities with aliases, mentions,
  story clusters, attack relations, source spread, a BM25F retriever with
  abstention, a lawyer-gated legal reference library, and a chat that
  refuses to answer without citations. That is a real base.

What is missing is **three kinds of memory**, and none of them is an AI
problem:

**(a) Offices over time.** "Who worked there" needs a table of who held
which office in which institution from when to when, with a source for each
row. The Assembly open data already supplies MPs. Wikidata supplies
ministers, mayors and party leaders for North Macedonia under a CC0 licence
through the `position held` property, with start and end dates — it is the
backbone to use. The Government and ministry sites fill gaps. Schema:

```
entity_roles
  entity_id, institution_entity_id, role, started_on, ended_on,
  source_url, source_kind (assembly|wikidata|official_site|article)
```

With this, "what happened at the Ministry of X in 2022" becomes a query,
and "the accuser was himself minister there in 2021" is one join.

**(b) Event memory per entity.** The clusters exist; what is missing is a
compact, dated, cited record per entity of what each cluster was *about*,
so that two years of coverage of one person is a few hundred lines rather
than four thousand articles. That is one Haiku call per cluster at
clustering time, stored, and it is what the precedent search runs over.

**(c) Precedent search.** "Has something like this happened before" is a
similarity question, and the retriever today is lexical. Add embeddings over
the cluster records from (b) — pgvector on PostgreSQL, a few thousand
vectors, trivial cost — and the chat gains "this resembles the 2023 case
at the same ministry, which ended with…" with citations. Lexical retrieval
stays for the article level, where it is already tuned and measured.

**Law.** The legal library and the lawyer gate stay exactly as they are.
"Do they have the right to accuse him" is legal advice; the product shows
the reviewed reference and the lawyer's note and says the rest needs
counsel. That restraint is a feature a political client will value once,
loudly, the first time a competitor's tool gets one wrong.

### Replace spaCy for extraction

Measured on 21 November: `xx_ent_wiki_sm` labels Христијан Мицкоски and
Димитар Ковачевски as **locations**, misses Дарко Јанкулоски entirely, and
clips Сања Доневска to a surname. There is no Macedonian-specific NER model
or benchmark in the current literature; GLiNER's multilingual variants list
Macedonian only in a community model trained on machine-translated data.

The practical answer is one structured Haiku 5.5 call per article that
returns summary, entities with types, the offices and institutions named,
sentiment toward each watched entity, and any attack relation — replacing
spaCy, VADER and the regex attack verbs in one step. The registry remains
the canonicaliser and the review gate remains the publication rule; the
model only proposes. Cost is in section 6: it is small.

This also answers the "no model installed" failure from 21 November —
there is nothing to install.

---

## 4. Facebook

The owner's plan is a bot driving the owner's own account on a daily
schedule. The position from 20 November stands and is not restated at
length: that collection is built to defeat Facebook's own controls and is
not something this work will write.

The business argument is the one worth adding. A political client paying
for comment intelligence will depend on it the week an attack lands. A
scraper on a personal account is suspended on exactly the days it matters —
election weeks, when behaviour that looks automated is what Meta is
hunting — and the data it produced is not something that can be cited to a
journalist or a lawyer, because the method cannot be stated. That makes it
the least reliable component in a product whose whole pitch is reliability.

What gets built instead, in order:

1. **Client-granted Pages** (`docs/OWNER_ACTIONS.md` §5, Tier 1). The
   client *is* the political figure; they grant their Page in one evening
   with no App Review. That yields posts, comments, comment authors and
   reply threads — the complete picture the owner wants — for the client's
   own Page, legitimately, with a method that can be stated. The comment
   authors become entities ("who is saying what") exactly as described.
2. **Logged-out public posts** from the ten portals, posts only. Measured
   on 20 November: comments are not available that way.
3. **Nothing on comments of Pages the client does not control**, until the
   Meta Content Library's commercial terms change or the client brings a
   Page admin along.

This is a paid add-on (`facebook_page` entitlement) because it costs
operator time to set up.

---

## 5. Weekly political summary

Yes, on the basic tier, and it should also be **free, public, and emailed**
— it is the cheapest acquisition channel this product can have. A weekly
"what happened in Macedonian politics, with sources" that a diaspora reader
forwards is how the next client hears of the product.

Build: one scheduled job on Sunday evening — the week's top clusters by
spread and by watched-entity mentions, one Sonnet 5.5 call producing a
brief with inline citations, stored as a report, rendered in the app, and
sent by email. The story-clustering and reach measurements it needs exist.
Cost per week is one call with perhaps 30,000 input tokens: about
**€0.10**. The client-specific version (their entities, their window) is the
same job scoped to a watchlist.

---

## 6. Pricing and the AI bill

### What the AI actually costs

Prices as of the current model table (Anthropic first-party rates, per
million tokens): Haiku 5.5 $0.10 in / $0.50 out; Sonnet 5.5 $2 / $10; Opus
5.5 $4 / $20.

**Ingestion is shared across all clients.** It scales with articles, not
subscribers. North Macedonia has 32 configured sources; at an assumed 400
articles a day (a figure to measure once the scheduler has run a week — the
real one may be half or double):

| Step | Model | Tokens per article | Per article | Per day (400) | Per month |
|---|---|---|---|---|---|
| Structured extraction + summary (§3) | Haiku 5.5 | ~2,000 in / 400 out | $0.0004 | $0.16 | ~$5 |
| Cluster record (§3b), ~100 clusters/day | Haiku 5.5 | ~6,000 in / 300 out | $0.0008 | $0.08 | ~$2.5 |
| Embeddings for precedent search | — | tiny | — | — | <$1 |

**Total ingestion AI: under €10 a month**, and it does not grow with
clients. The Batch API halves it for backfill. The historical backfill of
the 52,000-article corpus is a one-off of about **$20** on Haiku via Batch.

**Per-client cost is the chat and the briefs:**

| Feature | Model | Tokens | Per use |
|---|---|---|---|
| Chat question with 8 cited articles | Sonnet 5.5 | ~12,000 in / 800 out | $0.03 |
| Response draft (response pack) | Opus 5.5 | ~20,000 in / 1,500 out | $0.11 |
| Press-conference brief | Opus 5.5 | ~40,000 in / 3,000 out | $0.22 |
| Weekly brief, client-scoped | Sonnet 5.5 | ~30,000 in / 1,500 out | $0.08 |

A heavy political client asking 200 questions and generating 20 response
packs and 4 briefs in a month costs **about $10 in AI**. Prompt caching on
the system prompt and the retrieved context (which repeats across the
questions in one conversation) cuts the chat figure by more than half.

So the owner's fear — spending more on AI than earning — does not hold at
any plausible price. Where the money goes is elsewhere:

- **Operator time per political client**: identity verification, entity
  setup, approving attacker names in the review queue, legal references.
  Hours per client per month. This is the real cost of the Defence tier.
- **Hosting**: a managed PostgreSQL and one VM, €40–80 a month.
- **Data**: the Official Gazette subscription if the legal library is to
  stay current (≈€115/user/year, from `docs/IDEA_BACKLOG.md`).

### Model assignment

| Use | Model | Why |
|---|---|---|
| Per-article extraction, summaries, cluster records | Haiku 5.5 | Volume; 20× cheaper than Sonnet; structured output is what it is good at |
| Chat answers, weekly briefs | Sonnet 5.5 | Reasoning over cited context at a tenth of the output cost of Opus; use `effort: low` or `medium` for chat |
| Response drafts, press briefs, anything a client reads aloud | Opus 5.5 | Low volume, high stakes; what the client is actually paying for |

Keep `AI_GROUNDING_REQUIRED=true`. Add one post-check that does not exist
yet: every citation ID in a generated answer must be in the set the
retriever returned for that question. A model that cites a real article it
was not shown has still invented.

### A pricing ladder

The owner proposed base + add-ons (e.g. +€50/month per watched political
figure, three free response drafts). The existing pilot ladder in
`docs/PILOT_OPERATIONS.md` runs €199 / €499 / €999–1,999 / €5,000+. The
two can be reconciled; the add-on idea is right for *scope*, and the plan
idea is right for *who the client is*. For reference, Determ (the Croatian
monitoring tool most likely to be the comparison in this market) lists
€99 / €299 / €499 a month by topic count, with no Macedonian-language
promise. Sources at the end.

Proposed:

| | Price / month | Includes | Add-ons |
|---|---|---|---|
| **Reader** (free) | €0 | Weekly political brief by email | — |
| **Monitor** | €49 | Daily brief, 2 watched entities or topics, 30 chat questions, search | +€25 per extra entity; +€20 per 50 questions |
| **Desk** (journalist, analyst, agency) | €149 | 10 watched entities, unlimited chat at fair use, story spread, source trail, evidence packs, alerts | +€10 per entity; agency seats +€30 each |
| **Defence** (verified figure or party) | €399 | Everything in Desk + attack intelligence with human review, 5 response drafts, 1 press brief, cases, legal references | +€50 per response draft beyond 5; +€120 per press brief; Facebook Page +€80 |
| **Advisory** | from €2,000 | Analyst hours, custom sources, historical research | Scoped |

Three free response drafts for any Desk account is the trial the owner
asked for, as a `response_draft, quantity=3, period=once` entitlement.

Two notes on the numbers. The Defence price is below the current €999
floor because the cost that justified €999 — bespoke dashboards — is being
deleted, and the price should fall with it; the margin now comes from the
verified-only features and the add-ons. And every tier's AI cost is under
5% of its price at the usage assumed above; the number to watch is operator
hours on Defence accounts, which should be logged from the first client.

---

## What to build first

In this order, each a week or two:

1. **Entitlements** (§2): the two tables, `_consume`, the operator toggle in
   Admin. Small, unblocks every paid feature.
2. **Structured extraction on Haiku** (§3): replaces the broken NER; the
   registry and review gate stay. Measurable against the 52,000-article
   corpus the same way the registry was.
3. **The frontend rewrite** (§1): one chat-first screen. Mostly deletion.
4. **Weekly brief** (§5): one job, free tier, newsletter.
5. **Offices over time** from Wikidata and the Assembly (§3a), then cluster
   records and precedent search (§3b, c).
6. **Client-granted Facebook Pages** (§4), when the first client who
   administers a Page wants it.

Not in this list, deliberately: self-serve card billing, automated identity
verification, any Facebook comment collection outside Tier 1.

---

## Sources

Model prices: the current Anthropic model table (Haiku 5.5 $0.10/$0.50,
Sonnet 5.5 $2/$10, Opus 5.5 $4/$20 per MTok).

Determ pricing (third-party trackers; confirm on determ.com before quoting):
[Software Advice](https://www.softwareadvice.com/crm/mediatoolkit-profile/),
[Capterra](https://www.capterra.com/p/154479/Determ/),
[europeanstack](https://europeanstack.com/software/determ),
[AllAble](https://www.allable.ai/blog/media-monitoring-tools/).

Stripe and merchant-of-record availability for North Macedonia:
[Stripe-unavailable countries, checked Nov 2026](https://agentaos.ai/answers/which-countries-does-stripe-not-support),
[Indie Hackers, Oct 2026](https://www.indiehackers.com/post/stripe-isnt-available-in-37-of-85-countries-we-checked-who-pays-out-there-2026-data-c4ca231c5b),
[Selling from North Macedonia](https://agentaos.ai/countries/north-macedonia),
[Stripe global payouts recipient countries](https://docs.stripe.com/global-payouts/recipient-countries)
(payouts, not seller accounts). An older
[doola guide](https://www.doola.com/stripe-guide/how-to-open-a-stripe-account-in-north-macedonia/)
claims the opposite and is about two years stale.

Macedonian NER: [GLiNER](https://github.com/urchade/GLiNER),
[gliner-x-base](https://huggingface.co/knowledgator/gliner-x-base) (no
Macedonian in its list),
[GLiNER-MoE-MultiLingual](https://huggingface.co/Mayank6255/GLiNER-MoE-MultiLingual)
(Macedonian via machine-translated training data). The spaCy measurements
are in `docs/DEMO_FINDINGS.md` §3.

Facebook: `docs/OWNER_ACTIONS.md` §5 and `docs/IDEA_BACKLOG.md` entry 5
hold the measured and cited findings from 20 November.
