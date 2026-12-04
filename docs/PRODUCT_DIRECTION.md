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
| 2 | One dashboard; features as paid add-ons; verify who the client is | Agreed on all three — **done 27–28 November** | Delete the five personas; entitlements table; a claim-and-verify step for acting *as* a figure |
| 3 | Deep, referenced intelligence (history, institutions, precedent, law) | The hard half is **data**, not AI | Roles/offices over time, event memory per entity, precedent search; replace spaCy with structured Haiku extraction |
| 4 | Facebook through the owner's own account | **No.** Not for ethics alone — it would be the least reliable part of the product | Client-granted Pages (full data, legal), logged-out public posts, nothing else |
| 5 | Weekly political summary on the basic tier | Yes, and it should also be the free marketing surface | One scheduled Sonnet job over the week's clusters |
| 6 | Pricing that doesn't lose money on AI | Ingestion AI is ~€2/day *total*; per-client AI is cents | The cost ceiling is not the model bill; it is operator time per political client |

The single most important correction: **the two expensive things are not AI
tokens.** They are (a) the entity and roles data that makes "check the
history on this institution" answerable at all, and (b) the human review that
makes an attack attribution safe to show a politician. Price for those.

---

## 1. The interface — DONE 27 November 2026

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

### What shipped, 27 November 2026

`frontend/src/clientDashboard.tsx` is the one client screen: status
line, conversation, source rail. `clientWorkspaces.tsx` is deleted —
1,836 lines — along with the persona config, the persona switcher
tiles, the NEXT MOVE / SUCCESS SIGNAL / CAUTION sidecar, the
four-tile metric strips and the client tab bars. The frontend is
1,500 lines shorter than it was.

The palette is terracotta on paper (`--accent-*`, `#faf9f5` canvas),
the sidebar is light, and the display font is gone — one sans,
headings differ by size and weight. The chart series palette did
**not** follow the accent: one accent spent on every bar of every
chart is not an accent.

What moved rather than went:

- **Risks** are on Alerts, under "Needs attention", rendered by the
  surviving `cards.tsx` RiskCard with its response-pack, timeline,
  save-case and alert actions.
- **Cases and briefs** are a new page: today's brief with its
  recommended actions and PDF export, the case files, and the saved
  briefs as a plain list. The four-filter briefing board it replaced
  was a search box over a list most accounts read in one screen.
- The daily brief now loads for **every** client. The political
  figure was excluded because its own workspace rendered a brief of
  its own.

### What was removed and not re-homed

Three persona panels have no page any more, and their four client
queries were deleted with them — until then every client page load
paid for four requests whose answers nothing displayed:

- the PR agency's **triage** (`/triage`),
- the newsroom's **verification desk** (`/verification`), whose
  "Published together" line is the one piece of behaviour worth
  keeping if it is ever rebuilt — it has to check
  `same_moment_sources.length > 1`, because that list always
  contains the first outlet,
- the figure's **attack-change report** (`/changes`) and **saved
  topic watches** (`/saved-topics`).

The endpoints are untouched and still answer. The chat answers most
of what those panels showed, which is the case for leaving them out;
if a client asks for one back, it is a page, not a persona.

`frontend/tests/e2e/role-workspaces.spec.ts` was rewritten against
the new screen. It has never been run on the development machine —
Playwright's browsers are not installed and the release gate does
not invoke it — so it is a specification of the screen, not a
measurement of it.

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

### Verifying who the client is — DONE 28 November 2026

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

#### What shipped, 28 November 2026

Measured first, on a throwaway copy. An account whose name on file was
**"Some Stranger"**, with Христијан Мицкоски on its watchlist, asked for a
response pack and got back four first-person drafts speaking for him —

> We have seen the recent claims concerning Христијан Мицкоски…
> Our answer on Христијан Мицкоски is simple…
> We request that the source correct or clarify the statements made
> about Христијан Мицкоски…

— and then a PDF of them, and a press-conference briefing, all with
`200 OK`. Nothing anywhere asked whether the account was his. The sign-up
form was the whole of the check.

The rule above is now in the code. `clients` carries
`identity_verified_at`, `verified_by` and `verification_note`;
`_require_verified_identity` refuses the response pack and the press
brief with a 403 that names the account and says what is *not* affected.
Both PDF routes call the generating function, so one check covers four
endpoints and a fifth added later cannot route around it.

Four decisions worth stating, because each could have gone the other way
and only one of them is obvious:

- **The gate is on the client, not on the caller.** An analyst on this
  side generating the draft produces the same document in the same name.
  Checking the user's role would have left it open to everybody here.
- **It sits above the meter.** `entitlements.check` runs before the work
  and `consume` after it; the identity check runs before both, so an
  account that may not speak is told so without spending one of its three
  free drafts each time it asks.
- **Nothing is backfilled.** The migration adds three null columns and
  stops. Backfilling would have written "verified" against every existing
  row on the strength of the row existing — into the column that decides
  who may publish in a politician's name. Run against the demo database,
  all six accounts came out unverified, which is the correct answer for
  all six.
- **The client is told whether, not how.** `verified_by` is an operator's
  address and `verification_note` names third parties ("spoke to the chief
  of staff"); the client payload carries `identity_verified` and the date
  and nothing else. Both are on the staff route.

An operator records it on Admin → **Who may speak as themselves**: the
account list with its state, a required "How was it established?" field,
and Withdraw. Withdrawing clears the timestamp and keeps the note, so a
revocation does not erase why the account was trusted. The launch
checklist gained `identities_verified`, which on the demo database reads
*"1 of 6 active account(s) may generate a response draft or press brief in
their own name. Waiting: …"* — an operator learns this before a demo
rather than when a client rings to say a button stopped working.

One thing fixed on the way past: `ApiError` in the frontend kept the
status code and threw the server's explanation away, so every refusal in
the product rendered as "403 Forbidden" however carefully the server had
worded it. It now carries `detail` and `reason`, and the screens that
already render `error.message` show the sentence instead of the code.

Twelve mutations, twelve caught: removing either check, making the gate
always pass, letting staff bypass it, moving it below the meter, leaking
the operator and the note to the client, dropping the "say how"
requirement, wiping the note on withdrawal, renaming the checklist key,
defaulting the column to `now()`, backfilling in the migration, and
reporting every account as verified.

What this does **not** do: verify anybody. It records that somebody did.
The products of that hour — which domain the mail came from, who was on
the phone — are a human judgement and stay one.

---

## 3. The intelligence: history, institutions, precedent, law — (a) and (c) DONE 28 November 2026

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

### What shipped for (c), 28 November 2026

`src/intelligence/precedent.py` and a `history` mode in the chat. "Has
this come up before?" is one of the four questions the client screen
offers and it used to fall through to research — a lexical search for
the words of the question, which is not a search for an earlier
occurrence of anything. On the real corpus it answered a political
figure with a Formula One story.

It searches **story clusters, not articles**, so an episode is a story
with a date and a spread rather than a headline, and it tells three
answers apart:

- here it is, dated, with the outlets that carried it and a link;
- nothing matching is stored, **and the archive is deep enough for
  that to mean something**;
- the archive does not go back far enough to say — the answer that
  matters, because a client who says "this is the first time" when
  this is true has said something untrue in public.
  `entity_history.build_entity_history` already drew that line for the
  dossier; this is the same line for a specific allegation.

Four things the first version got wrong, each now guarded:

- **Today was its own precedent.** Whatever part of the current story
  the clusterer put in a second cluster came back as history. Episodes
  must now be a news cycle older (`MIN_GAP_DAYS`).
- **The retriever chose the subject.** A question with no content
  words retrieves noise; the noise named the entity. The subject now
  comes from a watchlist entity item, then the registry's own match on
  the question — which is what knows that "Владата" is the Government
  — and only then a retrieved entity whose name the question actually
  contains, longest first.
- **A topic was treated as a name.** "EU path and constitutional
  changes" expands to ЕУ, Европска Унија, уставни измени, and the
  first registry hit from that bag gave a party war room the history
  of the European Union. Only `entity` watchlist items name a subject.
- **An open question returned nothing.** "Has this come up before?"
  names no allegation, and refusing to answer reads as "no, never". It
  now returns the earlier stories about that name, explicitly labelled
  as the loose match it is.

Only approved entities are ever the subject. On the test corpus that
means a question about Панче Тошковски finds no subject, because he is
`needs_review` — the same cost the weekly brief pays, and the same
answer: work the review queue.

### What shipped for (a), 28 November 2026

The `entity_roles` table from the schema above, a Wikidata importer
(`src/ingestion/wikidata_roles.py`,
`scripts/import_wikidata_roles.py`), reads in
`src/intelligence/offices.py`, and office context in the chat's
history answer. "Who held office here in 2022" and "the accuser was
himself minister there in 2021" are now one query each.

The rule the whole thing turns on: **an undated statement never
answers a dated question.** Wikidata records that somebody held an
office far more often than when; a row with no start date is a true
statement about the office and useless about a year, and
`EntityRole.covers_year` is the single place that refuses it. Treating
it otherwise would put a date in a client's mouth that no source ever
said.

Two decisions that follow from what the source is:

- **A refusal is not an empty result.** The query service was in an
  active outage while this was built, rate-limiting to one request a
  minute and answering 429. A run that cannot fetch writes nothing and
  says so, because a half-imported office table has gaps that read as
  facts.
- **New names land in the review queue.** A Wikidata person the
  registry does not hold becomes a `needs_review` entity with their
  wikidata.org link, not an approved one. Same contract the extractors
  have — the source proposes, a human disposes — with a far better
  source and a citation attached. Approving them is the fastest work
  in that queue, and until somebody does it they stay out of
  client-facing answers. That is the third feature in a row gated on
  the review queue, which made it the product's main operator
  bottleneck — addressed on 28 November by making the queue decidable
  rather than by lowering the gate. See below.

Institutions are linked only when an approved organisation's name is
contained in the office's own name. A fuzzy match would attach a
minister to the wrong ministry, which is exactly the claim this table
exists to make checkable.

**Still not built: the Assembly half of (a), and the embeddings half
of (c).** The Assembly open data already in the repo supplies sitting
MPs and is not yet written into `entity_roles` — Wikidata covers MPs
too, so this is deduplication work rather than new coverage. The
similarity search needs an embedding provider and pgvector; precedent
matches on accusation category and headline words, says which of the
two it used, and links every episode so a claim can be checked in one
click rather than trusted. (b), the per-cluster record, is served from
the clusters themselves rather than stored — there is no AI summary to
cache yet.

### The review queue, 28 November 2026

Three features now wait on it, so what it costs per decision is what
they cost to turn on. Measured on a real 1,578-article corpus: **562
names waiting, 529 of them seen in exactly one outlet and 504 in
exactly one article.** Against that, the screen showed a name and a
mention count — "Ристо Шишков, 20 mentions" — and offered one PATCH
per decision. Nobody was going to start.

Two changes, neither of which lowers the gate:

- **The queue says what shape it is in and serves by evidence.**
  Corroborated (more than one outlet), repeated (more than once in one
  outlet), thin (seen once). On the test corpus that is 33 / 25 / 504,
  and the 33 are where a reviewer should spend the first ten minutes.
  The second tier is where a portal's page furniture collects: six
  names from one outlet's sports widget accounted for 237 mentions.
- **Each row carries the three facts that settle it** — the outlets,
  the article count, and one sentence the name appears in — and
  several can be approved or hidden in one call. Renaming and retyping
  stay per-name; a bulk control that offered them would be a way to
  mislabel fifty names at once.

Verified end to end in the browser against the real corpus: the whole
corroborated tier cleared in one click, the counts updated live, and
the queue dropped from 552 to 529.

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

## 5. Weekly political summary — DONE 27 November 2026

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

### What shipped

`src/intelligence/weekly_brief.py`, a Sunday 19:00 scheduler job per
country, `GET /api/v1/briefs/weekly` (public) and
`POST /api/v1/admin/briefs/weekly` (staff, run it now). Stored as a
`saved_briefings` row with `client_id = NULL`, one per week — a re-run
replaces it rather than leaving two briefs with no way to tell which is
current. Rendered on the client's Cases & briefs page.

Three decisions worth keeping:

- **The public route reads, it never composes.** Composition costs a
  model call, and an unauthenticated route that triggers one is a bill
  anybody on the internet can run up. It is the only route in
  `test_api_authorization.py`'s public allowlist that serves data, and
  the allowlist entry says why.
- **Stories are ranked by how many outlets carried them**, not by how
  many articles they produced. Ten pieces from one portal is a
  campaign; four from four portals is a week's news. A story carried
  once says so in the brief, in those words.
- **Only approved entities are named.** This has a cost the owner
  should see: in the test week the most-reported name was the Interior
  Minister, and he is `needs_review`, so the brief did not name him.
  That is the right trade for a public document — a wrong name in a
  private review queue is a task, in a newsletter it is a correction —
  but it means the names section stays thin until the registry grows
  or someone works the review queue.

### The email — DONE 28 November 2026

`src/delivery/brief_email.py`, a `brief_subscribers` table (migration
`93364f9f4d01`), four public routes, and a second Sunday job at 19:30.
Off by default and it refuses to run half-configured: no SMTP, no From
address, or no sender identity, and it reports *which* rather than
sending anything.

The whole design is about the recipient, because every one of these
failures happens in somebody else's mailbox where nobody here will see
it:

- **Double opt-in.** Anybody can type anybody's address into a public
  form, so a single opt-in list is a list of addresses somebody typed,
  not of people who asked. Subscribing creates a PENDING row and sends
  exactly one message. The click is the consent and is what gets
  recorded; an address that never clicks is **deleted** after 72
  hours, because an unconfirmed address is personal data with nothing
  behind it.
- **Consent the ЗЗЛП can be shown.** The row keeps the words agreed
  to, verbatim rather than by key, so rewording the form later cannot
  rewrite what somebody consented to; plus when, from what address and
  what client. An unsubscribed row is **kept**, which looks backwards
  and is not: a deleted row cannot stop the next form submission being
  mailed on the strength of the consent that was just withdrawn.
- **Per-recipient unsubscribe tokens**, minted at send time, plus
  `List-Unsubscribe` and `List-Unsubscribe-Post` so the mail client's
  own button works. The human link opens a page with a button rather
  than acting on the GET, because a mail provider's link scanner
  fetches every URL in a message and would take readers off a list
  they never left.
- **The sign-up answers one sentence whatever it found.** A form that
  distinguished "new" from "already subscribed" would be a way to ask
  whether a named journalist reads a political newsletter.
- **The send is keyed per address**, written as each message goes out,
  so a crash at message four hundred does not mail the first four
  hundred twice.

Composing the message turned up three things worth recording. The
brief's `body` is, with no model configured, one paragraph per story
restating the title, the spread and the outlets, each carrying an
`[S1]` evidence marker meant for a model — printed above the story
list it gives the reader the whole brief twice, with footnotes, so the
email prints it only when a model actually wrote it. The sentences the
brief composes in English and stores once (the subject line, the week,
"4 outlets reported this", the unconfirmed-story disclaimer) are
rebuilt per copy from the numbers and dates behind them, because a
Macedonian newsletter whose every second line is English reads like an
abandoned translation. And the HTML part now declares its own charset:
the MIME part always did, so the mail was never wrong, but anything
that takes the document out of the envelope turned Cyrillic into
mojibake.

**Still open:** bounce handling needs an inbound route this product
does not have, so a hard bounce is counted and logged rather than
acted on. There is no open or click tracking and none is planned. The
ЗЗЛП retention question and a deletion route are still with counsel
(`docs/OWNER_ACTIONS.md` §4), and what is built here records consent
rather than answering that.

**Not measured: the model path.** As everywhere else in this product,
no `AI_API_KEY` exists, so the brief that ships is the extractive one:
headline, outlets, how widely carried, links. It is honest and dull.
The Sonnet path is written and tested against a stub.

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

---

# Second pass, same day: what the first pass did not cover

The owner asked whether the first pass saw the whole picture. It covered
the six points raised and not the things around them. These are the gaps,
found by going back through the code rather than the brief, in the order
they matter.

## A. Source coverage is missing the portals where attacks start — DONE 26 November 2026

The country file has 32 sources: MKD, 360 Stepeni, A1on, Sloboden Pechat,
Fokus, Meta.mk, SDK, Makfax, Portalb, Zhurnal, Tetova Sot, Gazeta Lajm,
Almakos, INA, Koha, Flaka, Top24, FOL, E-Gazeta, Nistori, Lajme.mk, Alsat,
TV21, Telma, IRL, Prizma, TIME.mk, MIA, Balkan Insight, and three
placeholder Facebook pages.

Albanian-language coverage is good. What is absent is most of the
**partisan Macedonian-language portals and the two largest TV stations** —
Sitel, Kanal 5, Kurir, Republika, Nezavisen, Netpress, Press24, Nova
Makedonija, Vecer, Plusinfo, Denesen, Libertas. Those are where political
attacks are launched and amplified, and a product selling attack
intelligence that does not read them is reading the reaction and missing
the source. TIME.mk, as an aggregator, catches some of it second-hand,
which is not the same thing.

This is the most important gap in the document and it costs nothing but
configuration and a scrape rule per site. Do it before the pricing page.

**Done.** Fifteen were added: Sitel, Telegraf MK, Kurir, Republika,
Nezavisen, Netpress, Press24, Nova Makedonija, Vecer, Plusinfo, Denesen,
Libertas, Infomax, Lokalno and Brif. Each was checked rather than written
from memory — the host resolved, the feed parsed, and robots.txt allowed
both the feed and an article path for the scraper's user agent — and then
fetched through the product's own `RSSFetcher`: **150 articles, 15 of 15
sources, none empty**. Of those 150, **134 name an entity in the
registry**, with Христијан Мицкоски in 23 of them. That is the coverage
that was missing.

Three notes on what was decided rather than discovered:

- `reliability_score` is 0.5 on all fifteen, the "not assessed" default.
  Risk scoring counts an attack as high-reliability at 0.75 and above, so
  an unassessed partisan portal must sit below that line until somebody
  with local knowledge sets it. `political_leaning` stays "unknown" for
  the same reason: the label is an editorial judgement and nothing scores
  on it today.
- **Kurir, Netpress and Lokalno block AI training crawlers by name** in
  robots.txt — CCBot, GPTBot, ClaudeBot and others — while allowing
  general crawlers, which is what admits us. We read the feed, cite the
  article and link back, which is not training; but summarising their
  text with a model sits near the position they have stated, and it
  belongs in the brief for Macedonian counsel (Owner Action 4). The
  config says so at each of the three entries.
- **Kanal 5 is not in the list.** It publishes no feed: every path tried
  returned the homepage. It needs a listing scraper of its own.

One bug caught before it shipped, by checking rather than assuming: every
one of the fifteen include patterns had lost its scheme
(`^sitel\.com\.mk/.+` instead of `^https://sitel\.com\.mk/.+`), which
matches no absolute URL, so every article from every new source would
have been dropped as `not_in_include_patterns` — no error, no warning,
fifteen portals sitting in the config looking configured and producing
nothing. `tests/test_source_config.py` now fails on that shape, and on a
pattern that admits a foreign host, a feed listed under the wrong outlet,
a duplicate name, and a source reachable by no route at all.

## B. How a spokesperson actually finds out — the 07:00 brief DONE 29 November 2026

Alerts exist with four channels in the enum — email, webhook, Telegram,
in-app — and there is an email sender. There is no Telegram sender that
could be found, so that channel is a label. In Macedonian politics the
person who has to react at 07:10 is reading Telegram, Viber or WhatsApp,
not a dashboard. A Telegram bot is an afternoon's work and is the
difference between "monitored" and "told". Pair it with a **daily 07:00
brief** by email and Telegram, which is the same job as the weekly brief on
a shorter window.

### What shipped, 29 November 2026

Telegram is still not built; the owner declined it. The daily brief is.

What was there already: a job firing at 07:00 since the scheduler was
written. What it sent, measured on a database holding five overnight
articles naming the subscriber's own watchlist entry, was a country-wide
PDF whose email body carried three statistics —

> **0** Articles  **0** Sources  **0** Key Figures

— each of them the literal integer `0`, written into the template data
by the job itself, above an empty list of stories, under an
**Unsubscribe** link pointing at `#`. None of the five articles was
mentioned. A spokesperson reading that at 07:10 learned nothing and had
no working way to stop it arriving.

Now each account gets its own brief at 07:00: the headline, the summary,
its risk lines, and the overnight coverage with outlet and link. It is
composed by `compose_client_daily_brief`, which is the same function the
dashboard calls — lifted out of the endpoint so there is one composer
and not two, because a morning email and a morning screen that disagree
are worse than either alone.

Three decisions:

- **A quiet night is still sent.** A monitoring product whose morning
  mail simply fails to arrive is indistinguishable from one that died in
  the night, and the client cannot tell which from an empty inbox. The
  brief goes out saying nothing happened, in as many words.
- **It is not a mailing list.** The address is the one on the account,
  so there is no double opt-in and no one-click token; an operator turns
  it off per account (`POST /admin/clients/{id}/daily-brief`) and the
  footer says who to tell. The headers still mark it automated.
- **The send route dry-runs by default**, like the weekly one. It
  composes every message in full and sends none.

#### Two defects found underneath it

Building the mail surfaced two things that were wrong on the screen too.

**The two matchers disagreed.** `src/search/client_articles.py` says in
its own docstring that every client-facing surface selects through it
"so the quality bar is one decision rather than one per endpoint" — and
the two functions in it answered "what matches this watchlist item"
differently. `articles_for_watchlist_item` falls back to matching the
item's text when it has no registry id; `matching_watchlist_articles`
contributed **no condition at all** for such an item, so it matched
nothing. The watchlist route takes `entity_id` from the caller and
resolves nothing itself, so an operator who types "Христијан Мицкоски"
and picks no registry row creates exactly that item. The daily brief,
the dashboard and the chat read it as empty while the risk panel beside
them counted five articles. On the measurement database: 0 against 2 for
the same item, same window, same articles.

**The summary named the same subject twice.** With no confident attack to
lead on, `build_brief_summary` left `lead_item` as `None`, so every
ranked subject counted as an "other" and a figure watching one name read
*"Coverage matched Христијан Мицкоски … Also active: Христијан
Мицкоски."*

And one leak caught by its own guard before it shipped: risk items are
plain dicts carrying the internal row — `risk_score`, `attack_details`,
`watchlist_item_id`. A first draft reached for `.label` as an attribute,
missed on a dict, fell through to `str(item)` and put the whole
structure in a client's inbox. The guard that catches it decodes the
message body first, because a Cyrillic body is base64 in the envelope
and a check against the envelope passes while the reader sees everything.

The country-wide report still exists for the people who subscribed to
one. Its three statistics are now counted off the same window the
attached PDF is built from, scoped to the country it is about, and its
footer prints an instruction instead of a link that does nothing.

Sixteen mutations, sixteen caught.

### The names on a watchlist, 29 November 2026

The loose thread from the brief. A watchlist item of type ENTITY carries
a string somebody typed and, optionally, the id of a row in `entities`.
Nothing filled that id in: the create route took `entity_id` from
whoever called it and resolved nothing itself, so in practice every
tracked name was a string being matched as text.

Measured on the processed corpus — 1,578 articles, 13,998 entity
mentions — for names an operator would actually type:

| typed | matched as text | matched by registry id |
|---|---|---|
| Христијан Мицкоски | 95 | **116** |
| Венко Филипче | **29** | 22 |
| Али Ахмети | **14** | 12 |
| ВМРО-ДПМНЕ | 71 | **77** |

Both columns win somewhere, and that is the whole finding. The id
catches what the text cannot — the twenty-one extra articles for
Мицкоски inflect the name, capitalise it, or name him only in the body.
The text catches what the entity table has lost: of the ten articles the
id missed for Филипче, every one is Albanian and spells him **Filipçe**.

That last one was first written up here as "a surface form the registry
has not learned", and that was wrong. The registry holds `Filipche` as
his alias and the canonicaliser folds ç to ch. The mentions hang off
*separate* rows — `Filipçe`, `Venko Filipçe`, `Sipas Filipçes`, all
`needs_review` — whose stored `canonical_name` was written before the
canonicaliser learned to fold Albanian letters on 28 November and was
never recomputed. **766 of the corpus's 6,707 entity rows carry a
`canonical_name` the current canonicaliser would not produce.** The
unique key is (canonical_name, entity_type), so those rows cannot merge
with the approved one and every alias lookup misses them.

Recanonicalising the stored rows is the next section.

So resolving a name attaches the id and **keeps the text matching**. A
client watching a name can only see more than they saw yesterday, never
less; there is a guard that says exactly that, and a mutation that
turns the union back into a replacement is caught by it. Both functions
in `client_articles.py` were changed together, because that module
exists so the dashboard and the panel beside it answer the same way.

`src/search/watchlist_resolution.py` does the resolving, and asks the
curated registry before the database:

- "Мицкоски" → Христијан Мицкоски (surname alias)
- "Mickoski" → Христијан Мицкоски (Latin transliteration)
- "Filipçe" → Венко Филипче (Albanian spelling)

Three refusals, each deliberate: an entity that has not passed review is
never attached, because an id on a watchlist item is the product
asserting a fact about a client; two approved entities sharing a
canonical name are never guessed between, because a wrong id silently
answers every question about somebody else while the text at least
matches what was typed; and an id an operator chose by hand is never
overwritten, by the create route or by the catch-up pass.

`POST /api/v1/admin/watchlist/resolve` is the catch-up for everything
created before this, and it is a **report** until `apply=true` — an
operator should read what a run would change, and to whose watchlist,
before it changes it. The launch checklist gained
`watchlist_names_resolved`, which says how many tracked names are still
plain strings.

Twelve mutations, twelve caught. One more was written and discarded
rather than counted: removing the empty-value guard changes no
behaviour, because the lookup below it already finds nothing, and a
mutation that does not change behaviour is not evidence of anything.

### The canonical name is written once and read forever — DONE 29 November 2026

`canonical_name` is computed when an entity row is created, and every
lookup in the product compares against the stored string: the curated
lexicon merge, the watchlist resolver, and the unique key
`(canonical_name, entity_type)` itself. So a change to `canonicalize()`
reaches nothing already stored. It divides the table into rows
canonicalised the old way and rows canonicalised the new way, and
nothing reports it.

**What the route that already existed did.**
`POST /admin/entities/merge-lexicon-aliases` has been in the product all
along and does exactly this job. Run on the corpus as it stood, it
merged **26 rows and left Венко Филипче on 22 articles** — sixteen
mentions of the health minister still sitting on rows the product treats
as unknown names, because it compared the registry's alias `Filipche`
(canonical `filipche`) against stored values written before the Albanian
fold (`filipçe`). Two strings that should have been one.

**After recanonicalising first:** 763 rows rewritten, 3 merged on the
spot, and the lexicon merge then found **31**.

| | articles before | after |
|---|---|---|
| Венко Филипче | 22 | **31** |
| Панче Тошковски | 36 (needs_review) | **39, approved** |
| Бесар Дурмиши | 17 | **23** |
| Сашо Клековски | 13 | **14** |

Панче Тошковски — the sitting interior minister — was scattered across
**eight rows**, three of them typed as a location or an organisation,
none approved.

The union from the previous section is what made this safe to do at all:
while the entity table was wrong, clients were still seeing those
articles through the text. The merge lifts entity-only reach from 22 to
31 and leaves the union at 32, which is the shape a repair should have.

Three decisions:

- **A report until `dry_run=false`.** Rewriting the column every lookup
  depends on is not something to discover afterwards.
- **Hidden duplicates keep their old canonical name.** Two rows cannot
  hold one key, and nothing reads the canonical name of a row the
  product no longer shows. Where one row of a colliding group already
  holds the form the group is heading for, that row survives — otherwise
  the rewrite is refused by the database.
- **The merge now repoints everything.** Five tables carry an
  `entities.id` and the merge moved one of them. A watchlist item left
  pointing at the hidden duplicate refers to a row the product no longer
  shows, so a client watching a name through a resolved id would, after
  the merge meant to improve their coverage, have matched nothing at
  all. Watchlist items, saved briefings and office records now follow.

One guard was written and then deleted rather than kept: a branch that
dropped an office record the target already held.
`uq_entity_role_source_ref` is unique across the table rather than per
entity, so that state cannot exist, and a guard against something the
database forbids is not a guard.

Ten mutations, ten caught.

### The database the product is actually running on — 29 November 2026

Asked to run the recanonicalisation pass against the owner's own
database, I copied it to a scratch directory first and the copy would
not take the script at all: `table users has no column named
totp_secret`.

The database is stamped `3ed592c0780e`, **eight revisions behind**, and
`alembic upgrade head` fails on it with `table legal_articles already
exists`. Compared against the models it is missing **22 things the
product reads**:

- the whole `client_data_access` table — the append-only audit log of
  who read client data, shipped 28 November;
- the whole `brief_subscribers` table — the weekly brief's consent list,
  with its confirm and unsubscribe tokens;
- `users.totp_secret`, `users.totp_confirmed_at` and
  `auth_tokens.second_factor_verified` — the second factor;
- the three identity-verification columns on `clients`, shipped
  yesterday.

**Four features that shipped are absent from the data they run on**, and
nothing anywhere said so.

The cause is the start-up path. `create_all_tables(engine)` ran on every
boot; `create_all` creates tables that are absent, cannot add a column
to a table that exists, and writes nothing to `alembic_version`. So each
later migration's new *tables* appeared, each later migration's new
*columns* did not, and the version stayed where it was — which is why
`upgrade head` now dies on the first table that is already there.

Three changes:

- **Start-up no longer alters a database it finds in use.** An empty one
  is created and stamped, which is what a first run needs. One with
  tables in it is left exactly as it is, and what is missing is logged
  as an error naming the repair command.
- **`scripts/repair_schema.py`** reports the gap and, with `--apply`,
  closes it: missing tables, columns and indexes, a file backup taken
  before the first write, the head stamped afterwards, and the result
  verified against the models. It is **additive only** — the owner's
  database also carries `alerts` and `alert_notifications` from an older
  design, and a script does not decide to drop a politician's alert
  history on the strength of a comparison. On the copy: 22 applied, 4
  differences left for a person, and the comparison clean afterwards.
- **The launch checklist gained `schema_matches_models`**, which fails
  rather than warns. A missing audit log is not a warning.

**On a database it cannot copy, `--apply` refuses.** `backup_sqlite`
copies a local file and returns `None` for anything else, which is
right — a managed PostgreSQL has provider snapshots and copying one
from here would pretend to a guarantee this cannot give. Carrying on
quietly from that `None` was wrong: this product is heading for a cloud
database, and the one step that makes the rest safe would have been
skipped in exactly the place it matters most, silently. The operator
takes the provider's snapshot and passes `--snapshot-taken`, or
`--no-backup` as a deliberate choice.

A column the models declare NOT NULL is added with the model's own
default, which is what every row written since it shipped already
holds. Added nullable it would land wrong and the next comparison would
still report the table as not matching — a repair that does not finish.

Seventeen mutations, seventeen caught.

#### And the suite went red while this was being written

Three journalist-desk tests failed on `main` with nothing in the
application changed. The fixture pinned its three story clusters to
**30 October 2026 09:00** and the dashboard asks for the last thirty
days, so at about 12:40 that day the window moved past them. A release
gate had reported the suite green four hours earlier.

`tests/test_fixtures_travel.py` exists to catch precisely this — it was
written after five tests aged out in the same way — and it walked past
this one. It matches assignments to a set of names for "now"; the set
held `"FIRST"` and the fixture wrote `first`. Names are now matched
without regard to case.

### The drift report was reading a partial copy of the models — 29 November 2026

The repair described above worked. What it was told about the
database did not.

`inspect_drift` compares a database against `Base.metadata`, and a
model is only in that metadata once its own module has been imported.
`src/operations/schema_repair.py` imported `src/models/database.py`
and nothing else, so the metadata held 39 of the product's 41 tables.
The missing two, `alerts` and `alert_notifications`, are declared in
`src/processing/alerts.py` and read by the API on every
`GET /api/v1/alerts`.

The report therefore said:

    table alerts is not in the models
    table alert_notifications is not in the models

and on the strength of that line both were dropped from the owner's
database. `GET /api/v1/alerts` returned
`500 (sqlite3.OperationalError) no such table: alerts` afterwards.
Both tables were empty, so nothing but the definitions was lost, and
`data/dropped-alert-tables.sql` holds them.

Nothing in the comparison was broken. It answered precisely the
question it was asked — *what is in this database that is not in the
metadata I am holding* — and that was read as *what is in this
database that the product does not use*. The two questions have the
same answer only when the metadata is complete, and nothing said
whether it was. This is the instrument-before-the-measurement defect
again, and the most expensive version of it so far, because the
instrument was trusted enough to delete with.

`load_all_models()` in `src/models/database.py` imports every module
that declares a table; `inspect_drift` and `create_all_tables` both
call it first. `MODEL_MODULES` lists them, and
`tests/test_model_registry.py` walks `src/` for `__tablename__` and
fails if a module is missing from that list — so the next module
somebody adds cannot repeat it. Four mutations reverted, four caught;
the one that matters runs the repair tool in a subprocess that has
imported nothing else, because `load_all_models` is process-global
and an in-process guard passed with the loading deleted.

The report now reads `add table alerts` — a table the product needs
and the database has not got — which is what it always was.

## C. Security for a political product — DONE 28 November 2026

No two-factor authentication, no audit log of who read what, no session
expiry policy were found. The product will hold, for a politician, a list
of everyone attacking them and drafts of what they intend to say. That is
material somebody would try to read. Before the first Defence client:
TOTP second factor for staff and Defence accounts, an append-only log of
client-data reads, short sessions. These are small.

### What shipped

TOTP for staff and for Defence/Campaign clients, written against the
standard library and checked against RFC 6238's own published vectors
(`src/api/totp.py`, `tests/test_two_factor.py`) rather than taking a
dependency on the one path that decides whether a stranger can read
that material.

An account that must carry a second factor and has not enrolled can
reach **nothing but the enrolment route** — refusing the enrolment
page too would make the requirement unenforceable rather than
enforced. A wrong code counts toward the login throttle: six digits is
a million values and unthrottled that is an afternoon, and asking for
the code without counting the attempt would also be a free oracle for
whether the password was right. Disabling needs a current code, not
just a session.

Those accounts get two-hour sessions instead of twelve.

`client_data_access` records every read of a client's page — including
attempts that were refused, against the account they were aimed at —
and the client can read their own record. It stores the route
template, never the filled path or the query: the operational request
log next door is deliberately the opposite trade and
`src/api/access_log.py` explains why.

**Rollout note:** this is on by default, so on the deploy that carries
it every staff account is locked to the enrolment route until it
enrols. That is the control working. It also broke 65 existing tests
on the first run, which is how the blast radius became visible; the
suite now runs with the requirement off and `tests/test_two_factor.py`
turns it on.

Also: comments and NER extraction store the names of private individuals.
North Macedonia's personal-data law (ЗЗЛП, aligned with the GDPR) applies.
A retention window for comment data and a deletion route are needed, and
this is one of the questions for the Macedonian counsel already listed in
`docs/OWNER_ACTIONS.md` §4.

## D. Language -- DONE 28 November 2026

Drafts already carry mk / sq / en text with reviewed translations
(`src/i18n.py`). The interface was English only. An Albanian-speaking party
is a natural Defence client and will not use an English dashboard. The note
here said to translate once the frontend was one screen (§1); that happened
on 27 November, so it was done on 28 November.

`frontend/src/i18n.ts` holds 51 keys in English, Macedonian and Albanian;
`frontend/src/language.tsx` carries the choice, picked in the sidebar in
each language's own script (English · Македонски · Shqip) and remembered in
`localStorage` under `newsintel_language`. A client row's `language` is the
default for a reader who has not chosen.

Three things worth keeping in mind:

**Intl has no Macedonian or Albanian in this browser.** The obvious way to
print a date is `Intl.DateTimeFormat`, and it does not raise on a locale it
has no data for -- `supportedLocalesOf(["mk", "sq"])` comes back empty and
the output is silently en-US. The status line opens with the weekday, so
that failure would be in the first words a client reads. `i18n.ts` carries
its own weekday and month tables behind an `intlKnows()` guard, and
`tests/test_translations.py` checks they are complete, because a short
table prints `undefined`.

**The chat router had never seen Albanian.** It learned Macedonian when the
corpus did, but no Albanian question could reach it while the buttons were
in English. Translating them sent Albanian questions to a matcher with no
Albanian in it, and "A ka ndodhur kjo më parë?" -- the precedent button --
fell through to a lexical search for the words of its own question. The
mode lists and the retriever's stopwords now carry Albanian, and
`test_a_button_is_routed_the_same_way_in_every_language` fails if a button
reaches different modes in different languages. A second one-word fix came
out of the same pass: the matcher knew "source" and "portal" and not
"outlet", so the screen's own "Which outlets are driving ...?" button
reached the sources answer only when the watchlist label happened to
contain the word "attack".

**What is translated is the chrome, not the content.** Watchlist labels,
entity names, headlines and the server's own answers stay as they are --
the answers are English prose from `_client_chat_answer`, and making the
server answer in the reader's language is a prompt and a model, not a
dictionary. That is separate work and is not done.

> Half of that was wrong, and it was corrected on 29 November 2026. It
> is true of the chat answers. It was never true of the **brief**,
> whose headline, summary, recommended actions and risk-row advice are
> fixed templates in Python -- which is precisely what a dictionary
> translates. See "The brief was still in English" below.

The translations are Claude's and have not been reviewed by a Macedonian or
Albanian speaker. The tests check that they are complete and well-formed --
every key present in every language, no placeholder lost in translation, no
language still English. No test can check that they are good, and a passing
run should not be read as saying so. A review by a speaker of each is in
`docs/OWNER_ACTIONS.md`.

### The brief was still in English — DONE 29 November 2026

The interface was translated on 28 November. The sentences inside it
were not, and the note above explained that away with an argument that
only covers half the ground.

Measured against three accounts -- a Macedonian figure, an Albanian
party and a Macedonian reader -- over a corpus of ten articles about
one watched politician: **26 of 26 server-composed lines came back in
English**. A Macedonian account's own dashboard opened

    брифот е готов: Христијан Мицкоски: medium coverage to check before writing

Macedonian chrome, English content, in one sentence. The product's own
argument for translating the interface was that an Albanian-speaking
party will not use an English dashboard; a Macedonian dashboard that
says `medium coverage to check before writing` is that objection with
one more step in it.

`src/phrasebook.py` holds 100 sentences in English, Macedonian and
Albanian: the four advice tables (a newsroom, an assessor, a reader,
and the client the coverage is about), the brief's headline for each
persona and severity, the summary frame, the per-type next step, and
the whole reader's digest. `_recommended_action`, the brief composers
in `src/api/main.py`, `build_brief_summary` and `build_reader_digest`
all take the reader's language; an account whose language is unknown
or unset gets English rather than an error. Re-measured the same way:
**0 of 26**.

Four things learned building it.

**Sentences are keyed whole, including by severity.** The obvious
design is one template with a `{severity}` slot, and neither language
survives it: adjectives agree with their noun, so "medium" is `средна`
beside покриеност and `среден` beside сигнал. A slot would have to know
the gender of the noun it landed next to. More keys, no agreement to
get wrong.

**The quoted allegation stays in the language it was published in.**
`_lead` lifts a sentence verbatim from an article; only the frame
around it moves. Translating it would be putting words in an outlet's
mouth.

**Two English habits had to go.** `item(s)`, `outlet(s)` and
`subject(s)` have no bracketed-plural equivalent in either language,
so both forms are written out -- which reads better in English too.
And the empty brief said "No stored articles matched this
political_party watchlist": a database enum, in English, in a sentence
about somebody's own account.

**The measurement was wrong before the thing it measured.** The first
pass asked only whether a line contained Cyrillic, and an English
sentence with a Macedonian politician's name in it answered no. It
reported 17 of 26; the honest number was 26 of 26. The guard has the
same hazard and does not rely on the same trick: a summary that leads
on an attack quotes a Macedonian article, so it contains Cyrillic
whatever language the frame is in. `test_no_english_frame_survives_in_a_translated_brief`
derives the English literals from the phrasebook itself and asserts
none of them is in the line, so a phrase added later is covered
without anybody remembering to.

Fifteen mutations reverted, fifteen caught -- four of them only after
the guard that let them through was rewritten.

Two things deliberately left in English. `build_situation_summary`
feeds the chat answer and the response pack: the first is generated
prose that does need a model, and the second carries its own reviewed
mk/sq text in dedicated fields, so translating the frame would leave a
sentence half in each. And the operator screens, because staff work in
English.

**These translations are Claude's and have not been reviewed by a
Macedonian or Albanian speaker.** `tests/test_phrasebook.py` checks
every key exists in all three, that no placeholder was lost or
invented, that nothing was left in English and that the Macedonian is
in Cyrillic. None of that is a check that they are good, and a passing
run must not be read as one. `docs/OWNER_ACTIONS.md` section 6f now
covers these as well as the interface strings.

## E. Onboarding, concretely — DONE 29 November 2026

Sign up → say what you are (sets default entitlements) → pick what to watch
by searching the registry, or request an entity that is not there (lands in
the review queue) → verification only if the account will *act as* a figure
→ the first brief appears immediately, because the corpus already holds
the history. A new client must never see an empty dashboard; the backfill
is what makes day one credible, and it is a one-off ~$20 on Haiku Batch.

### What it did before, measured — 29 November 2026

Walked as somebody who is not a client yet, against a corpus holding
twelve articles about a watched politician across the previous twelve
days. Four of the five steps stopped:

| Step | What happened |
|---|---|
| Sign up | No route of any kind. `POST /api/v1/clients` answered an unauthenticated caller `401 Missing bearer token`, and `403 Staff role required` with anything less than an operator's token. |
| Say what you are | The client type was a card on the login screen explaining what the user would see. Entitlements came from the plan alone, so a party and a diaspora reader on the same plan held identical rows and the answer granted nothing. |
| Pick what to watch | `POST .../watchlist` with the client's own token: **403 Staff role required**. Every name on every watchlist had to be typed by an operator. |
| Request a missing name | Nowhere. No route matched. |
| The first brief | The dashboard filled — 12 matched articles, 1 risk row. The brief beside it read *"no new watchlist movement in this brief window"*, because a daily brief covers a day and the account was minutes old. |

The last one is the one worth dwelling on. Nothing was broken: the
brief was answering "what changed since yesterday?" for somebody who
had never had a yesterday here, and the true answer to that question
is nothing — which is also the least useful sentence this product can
produce on the morning somebody starts paying for it.

### What shipped, 29 November 2026

**Sign-up is an invitation, not a public form.** An operator issues a
link to one address (`POST /api/v1/admin/onboarding/invitations`);
everything after the link is the client's own hands. The build order
already excludes self-serve card billing, and the reason applies
harder to the account itself: this product holds, for a political
figure, the list of everybody attacking them. A form that lets anybody
open an account naming themselves a party is a form that lets anybody
open one naming themselves *somebody else's* party. Only the token's
hash is stored, so a lost link is re-issued and never looked up; a
token that is wrong, spent, revoked or expired all get the same
sentence, so the route cannot be used to ask which.

**What you are sets the shape; the plan sets the size.** The type
decides which features make sense at all and which trial comes with
it — the three free response drafts the ladder names, as a `once`
grant that does not refill, and no response assistant, war room,
press brief or draft for a newsroom, analyst or reader *on any plan*.
The plan the operator sold decides the ceilings. One trap found while
building it: `allowance` ignores the plan bundle entirely once any
grant row exists, so a three-draft trial written over a Defence plan
that includes five would have taken two away. The trial is a floor,
never a ceiling.

**A client picks their own names.** `POST`/`DELETE .../watchlist` take
the client's own token now and check ownership rather than role; the
plan limit, which counts rows rather than trusting the caller, is
what stops abuse. A name the registry does not hold goes to
`POST .../entity-requests` — its own operator list, not a tier of the
extraction review queue, because that queue ranks by how many outlets
carried a name and a name a client typed has none. The name is
watched as text immediately, so nobody waits on a curation decision
to see coverage, and approving points the request at a registry row
rather than minting one.

**The first brief covers the history.** `src/onboarding/first_brief.py`:
for the first 24 hours of an account the window is the plan's own
history ceiling capped at 14 days, and 1 day after that. `period_days`
in the response says which was used, the summary is written from the
same number, and the empty-brief sentence now names its window instead
of saying "the selected window" — a quiet morning and a quiet
fortnight are very different news about a politician. The 07:00 sender
uses the same function, so the first mail is the catch-up too. The
screen pinned `days=1` into the URL, which meant the fix was invisible
there until that was removed; the PDF export takes the same window as
the brief it exports, for the same reason.

Guards in `tests/test_onboarding.py`, 30 of them, 24 mutations
reverted and every one caught. The first version of the withholding
guard was a journalist on Basic and survived its mutation, because
Basic grants none of those features to anybody — it was checking the
plan bundle and calling itself a guard. It now runs on Defence.

Two things deliberately not done. The in-app brief headline was still
English in a Macedonian interface — ~~a section D gap, not this one~~
**closed later the same day; see "The brief was still in English"
above.** And a client can pick names during onboarding but has no
screen to change them afterwards; adding a watchlist panel to a
dashboard section 1 exists to empty would be undoing that work, so it
waits for a decision about where it belongs.

## F. Measurement — DONE 28 November 2026

All three halves now have a graded set. The entity one: `evals/entity_extraction/gold.jsonl`, 90 real articles
from 26 sources in Macedonian and Albanian -- the fifteen partisan
portals among them -- 703 hand-labelled entities, scored by
`scripts/evaluate_entity_annotations.py --extractor`.

What it says about what ships: **precision 52%, recall 44%** with the
local spaCy models, against **82% / 18%** for the curated registry
alone, and calibration and holdout agree to within a point.
Organisations recall 21%. Albanian scores less than half what
Macedonian does on precision. The partisan portals score like
everything else (56% / 41%), so the problem is the extractor, not the
outlets. The full table and the error classes are in
`evals/entity_extraction/README.md`.

The Haiku arm is built (`src/processing/llm_entities.py`, settings
`ENABLE_LLM_NER` / `LLM_NER_MODEL`) and **has not been run**: no
`AI_API_KEY` exists on the development machine. One command and a few
cents answers whether it beats the numbers above, and responses are
cached so the answer stays reproducible. Until it is run, nothing
should claim the switch is an improvement.

### Attack relations — DONE 28 November 2026

`evals/attack_relations/`, 130 (article, target) pairs hand-labelled
from the 26 November corpus, scored by
`scripts/evaluate_attack_relations.py`. The unit is a pair because one
article is an attack on one politician and a report about another, and
38 of the 130 carry an attack -- 10% to 23% of all pairs in the corpus.

**What shipped that morning scored precision 38%, recall 29%, and put
the right name on 6 of the 11 accusers it printed.** Seven defects came
out of reading the failures, all of them mechanical, and after them the
same set scores **precision 74%, recall 45%, 6 of 9 names right**. The
two that matter beyond this product:

- **`обвинителство` contains `обвини`.** The Public Prosecutor's Office
  spells the attack verb inside its own name and the match was a
  substring, so naming the institution was an accusation -- a third of
  everything the extractor reported.
- **Direction was never checked.** Target plus attack word in one
  sentence was enough, so a party that held a press conference accusing
  the government was told *it* had been attacked. That is not a near
  miss; it is the opposite of what happened, shown to the person it
  happened to.

What no word list can reach: **ten of the 38 attacks contain no attack
word at all** -- "Владата не презема доволно мерки", "VLEN-i është
partner i dobët". Outside the attack-word vocabulary recall is zero, and
weighting says that stratum holds about half the attacks in the corpus.
Those are the argument for structured extraction, not for a longer list.
**Albanian attribution is zero**: ten attacks, no attacker named. Part
of the reason recorded here was wrong -- two of the seven unreachable
Albanian accusers were Venko Filipçe, whose record the registry held
all along under his Cyrillic name, and whose Albanian spelling never
matched because the registry's canonicaliser did not fold ç and ë the
way the search layer does. Folding them took Albanian reachability from
2 of 9 to 4 of 9. The rest were genuine registry gaps, and on 28 November seven
office-holders and spokespeople and three organisations were added --
including **Панче Тошковски, the sitting interior minister** -- each
written from a sentence in the corpus rather than from memory. Named
attackers the registry can reach went **21 of 32 to 27 of 32** (mk 17→21,
sq 4→6) and the names the product prints went **6 of 9 right to 7 of
10**. The entity eval moved up on both splits with it.

Who is deliberately still absent: foreign figures (this registry is
domestic by design), and private people -- a mayor's brother posting on
social media, a columnist who writes that he is not in politics, a
security analyst on a podcast whose surname reaches an actor and a
footballer. A registry entry is a name this product is willing to print
beside an accusation.

### Chat answers — DONE 28 November 2026

`evals/chat_answers/`, 26 questions asked of six client workspaces over
the 26 November corpus, 489 hand-read judgements, scored by
`scripts/evaluate_chat_answers.py`. Twelve of the questions are not
invented: they are the four one-click prompts the dashboard builds from
each client's own watchlist, in all three interface languages, recorded
exactly as the product composes them.

**What shipped that morning: of the citations under its answers, 23 of
150 were about what was asked -- 15% -- and it found 4 of the 57
articles that answer the questions, 7%. It never once said it had
nothing.** After nine fixes the same set scores **35% / 47%, 4 of 4 on
saying so, and 96% on answering the question that was asked.**

Two of the nine are worth knowing beyond this product:

- **The thirty-day window was the last three hours.** The chat reads a
  client's matched articles newest first and keeps 120. A party war
  room matched 744 over thirty days and the newest 120 spanned under
  three hours, so a question about a bank failure from a fortnight ago
  searched one evening of unrelated coverage -- while the restrictions
  line told the client they were being answered over thirty days. That
  one defect is almost all of the missing recall: lifting the cap alone
  took 7% to 47%.
- **The question was searched for with the words it was asked in.**
  "Што е кажано за мене оваа недела?" has no subject in it, so the
  query became оваа and недела; the top citation was an article about
  Sunday as a working day, a bear in a library was number six, and the
  confidence read "high".

What no retrieval fix reaches: **an English-language client cannot
search this corpus at all.** The word *budget* is in no article in the
window, because the articles are Macedonian and Albanian, and the
product ships an English interface. That needs the question translated
before it is searched, or the articles indexed in English. The chat now
at least names the word it has never seen.

### What the three evals were measured on — 28 November 2026

All three were scored against a corpus of which **100 of 1,578 articles
had ever been through the processing pipeline**. An article is stored
with `is_processed = False` and has no entity mentions until the
pipeline reaches it, so until then it is invisible to attack detection,
to the chat's entity signal, to the dashboard's connected entities and
to every alert that joins on a mention. Nothing in the product said so:
every operator signal it has is about ingestion -- did the scheduler
run, did the sources answer, how much of what came back was new.

`/api/v1/admin/live-ops` now carries a `processing` block (stored,
processed, pending, the share the intelligence is actually built on,
and how long the oldest waiting article has waited), the screen stops
reading "healthy" while anything is pending, and reads
"action_required" below half. Running
`scripts/reprocess_entities.py --apply` over this corpus took the
approved person count from 5 to 37 and the entity mention count from
1,136 to about 14,000.

The entity and attack evals are unaffected: both run their extractor
over article text directly rather than reading stored mentions. The
chat eval is not. Scored against a processed copy of the same corpus it
reads **37% / 51%** rather than the 35% / 47% in its README -- entity
mentions feed the retriever's entity bonus, so articles naming a
watched figure rank above articles that merely share its words. The
README's numbers are the honest ones for what a client met that day;
the processed figures are what the same code does once the pipeline has
caught up, and the gap between them is the cost of the backlog.

### The review queue, 28 November 2026

Processing the corpus put **6,616 names** in the entity review queue
where there had been about 560 — 1,271 carried by more than one outlet,
147 seen more than once in one outlet, 5,198 seen once. The queue was
already tiered and already had bulk review, both built when it stood at
562.

What did not survive the size: the tiers were **counted** with one
query and **served** from another — the 800 names with the most
mentions, filtered afterwards to whichever fell in the asked-for tier.
A name two outlets carried but few articles mentioned was never in that
window, and reviewing did not bring it closer. An operator who worked
the queue until it served nothing reached 992 of the 1,271 corroborated
names and 64 of the 147 repeated ones: **362 names stayed in the number
on the screen with no page that could show them.** The tier is now
chosen in the query, and every tier drains to zero.

Review decisions do survive a reprocess — checked rather than assumed,
and now guarded: a hidden name stays hidden and an approved one stays
approved when the pipeline sees it again.

**The launch checklist did not ask.** Its ten checks were all about
getting articles in and keeping them clean; none asked whether the
pipeline had read any of them. On the 6%-processed corpus it reported
"Entity quality clean: pass", "Story validation ready: pass" and "Daily
digest ready: pass" — each true of the six per cent it could see — and
flagged the scheduler and the alerts instead. It now carries a **Corpus
processed** check that fails below half, and an **Offices on record**
check, because `entity_roles` is empty: `office_summary` answers "what
has this person held" for every history question the chat is asked, and
with no rows it says nothing and said nothing about saying nothing.
Filling it needs `import_wikidata_roles.py` or `ingest_assembly.py`,
both of which reach a network this machine has not been asked to use.

The top of the corroborated tier is foreign place names — Украина,
Европа, Русија, Црна Гора — which the curated registry deliberately
does not hold. That is a first day's work on a fresh corpus, not a
defect, and the decisions persist.

### The weekly brief's first sentence, 28 November 2026

The brief is public, free and outbound -- the cheapest acquisition
channel this product has, per section 5 -- and its opening sentence is
a count. The count was every article in the database for that week:
every country, and the ones the quality audit had already excluded.
The stories under it come from one country's clusters.

Composed from the real corpus with 500 Serbian articles added, a brief
headlined "North Macedonia: the week of 23-29 November 2026" announced
**"1701 articles were collected"** over eight Macedonian stories. None
of the 500 had informed a line of it. `scripts/add_country.py` exists,
so the second country is a matter of when, not if. The count now joins
the source and honours the quality filter.

The same function had two silences and one sentence for both. With no
clusters it said "No stored coverage... a gap in what we collected"
even when hundreds of articles were on file and only the grouping had
not run -- which sends somebody to fix the scrapers. The two now read
differently.

### Alerts, 28 November 2026

The alert path had never been run against this corpus — the `alerts`
table is empty in every database here — so it was evaluated on a copy
with the rules a client would plausibly set. Evaluation writes to the
database and dispatches nothing, so nothing was sent anywhere.

Four of five fired, and every one of them misreported itself. The
`matched_articles` list is a sample: each evaluator caps it at ten, and
the email and webhook show five of those. The message carried whichever
number that evaluator happened to have, so one event produced three
numbers that disagreed:

| alert | said | recorded | sent | actually |
|---|---|---|---|---|
| entity: Мицкоски | 10 | 10 | 5 | **116** |
| keyword: оставка, скандал | 55 | 10 | 5 | 55 |
| story spread | 10 | 10 | 5 | **34** |
| volume: буџет | 112 | 10 | 5 | 112 |

The entity one is the quietest: "10 new articles mention Христијан
Мицкоски" when 116 did, with nothing to suggest anything was missing.
An alert is a push notification and the number in it is the whole
message for anyone reading on a phone.

The count is now kept apart from the sample. `AlertEvaluation.matched_count`
is how many there are, the notification records that rather than what
fitted, and the email and webhook end with "showing 5 of 55" whenever
the two differ.

## J. Lighter, and one question fewer — 30 November 2026

Two things the owner asked for.

**The palette was too heavy.** Surfaces moved and the ink did not:
what makes a page sit heavy is the fills, the borders and the shadows
under them, and lightening the paper *raises* the contrast of text on
it. Canvas `#faf9f5` to `#fdfcf9`, sidebar `#f2f0e9` to `#f8f6f1`,
lines and shadows softened, and the two quiet accent washes behind a
selected card lightened most of all, because a tint that is nearly
the accent reads as a filled block. Five cool blue-greys left from
the old template (`#f6f8fa`, `#e4e9ef`, `#fbfcfd`, `#e5eaf0`,
`#f4faf9`) were pointed at the warm tokens: a second neutral family
nobody chose, and the thing making the page look muddy next to a warm
accent.

Lightening a palette pushes pale text toward its background, and
three things turned out to be under the line -- two of them from
before today. `--subtle` was 3.91:1 and had been since it was
written; the lighter paper paid for darkening it to 4.8:1. The
sidebar's section labels were `#8b918a`, a cool grey at eleven
pixels, measuring **2.98:1**. The warning pill was a hair under 4.5.
And the disabled "Ask" button was white on a pale fill at 1.41:1 --
formally exempt, since disabled controls are, which is not the same
as readable when the word is the label telling you what the box is
for.

All of that was found by measuring the rendered page in a browser,
which the suite cannot do, so `tests/test_palette.py` does the next
best thing: it reads the tokens out of the stylesheet and checks the
twenty pairs the eye lands on, plus one test that looks for text
colours hard-coded outside `:root`, because that is how `#8b918a`
survived. Deliberately not asserted: `--line-strong` against the
paper. It is a hairline and the edge of an input, and 1.4.11 asks
3:1 only of a boundary *required* to identify a control -- these are
identified by a white fill and a label, and forcing 3:1 would put a
hard grey rule round every field, which is the weight being removed.

**The login asked a question it could not act on.** Seven "choose
dashboard type" cards filled the page under "Pick the workspace,
then sign in with your own account", and the page admitted in its
own copy that "selecting a dashboard type does not grant access".
What an account is was decided when it was created; the server sends
the right workspace back with the token. The cards are gone and the
page is one form, with a line saying accounts are opened by
invitation so that removing them does not leave somebody stuck.

The question itself is good and is now asked once, in the place the
answer does something: the second screen of onboarding, where it
sets what the account starts with (section E). Guarded in
`tests/test_login_screen.py` and in the e2e spec, whose `signIn`
helper no longer clicks a workspace first.

Eight mutations reverted, eight caught -- one after the guard was
rewritten. The test for "the page says how to get an account"
searched the component for the word *invitation* and passed with the
sentence deleted, because a code comment above the form cites
`src/onboarding/invitations.py`. The helper strips comments now:
a comment is not something a person signing in can read.

## I. Built on the server, with no way to reach it — 30 November 2026

Found by crossing the 139 API routes against what `frontend/src/api.ts`
actually calls. Four capabilities exist, are tested, and have no screen.
None of them is half-built; each is a server feature waiting for a page.

**Second-factor enrolment — DONE 30 November 2026.**
`REQUIRE_SECOND_FACTOR_FOR_STAFF` defaults to **true** and the Defence
and Campaign plans are in `REQUIRE_SECOND_FACTOR_FOR_PLANS`. Those
accounts logged in, got `second_factor_setup_required: true`, and
could reach nothing but `/api/v1/auth/2fa/setup` until they enrolled —
and no page called it. `docs/OWNER_ACTIONS.md` 6e honestly documented
the `curl`, which is fine for the owner and not fine for a
€399-a-month client whose press officer is the one locked out.

There is a screen now: `frontend/src/secondFactor.tsx`, reached from
`App` before the login screen and before the product, because a
session that owes a factor answers three routes and refuses the rest,
so neither of the others can do anything for it. Confirming unlocks
the same session. Signing in afterwards shows a code box, and only
once the server has asked for one — most accounts carry no factor and
should not be shown a field they cannot fill. A reload part-way
through comes back to the enrolment screen rather than into a product
that 403s every panel; `request` in `api.ts` raises a distinct event
for that 403, because the session is good and signing the person out
would be wrong.

The QR is rendered server-side (`src/api/qrcode_svg.py`) and adds no
dependency: reportlab is already in `requirements.txt` for the PDFs
and carries a QR encoder. Only the matrix is taken from it — its own
SVG renderer emits one `<rect>` per module, 60 KB for a string this
long, against about 5 KB for a single path of row runs. Nothing new
crosses the wire; the provisioning URI was already in the response.

Guarded in `tests/test_enrolment_screen.py` (ten) and
`frontend/tests/e2e/second-factor.spec.ts` (four, skipped unless a
code source is configured, because a six-digit code cannot come from
a fixture). Eight mutations reverted, eight caught — three only after
the guard that let them through was rewritten. The quiet-zone test
compared the margin against the constant that sets it, so setting the
constant to zero made the assertion `>= 0` and it agreed; and the
wiring test matched strings anywhere under `frontend/src`, so deleting
the screen's import and the branch that shows it left the words in a
type declaration and in the JSX of a component nothing rendered.

**The billing system — DONE 30 November 2026.** Section 2 settled it:
"an operator toggling an entitlement after a transfer arrives is the
correct billing system for the first year."
`POST /api/v1/admin/clients/{id}/entitlements` was that toggle and had
no screen, so every payment received was a `curl`.

`frontend/src/adminEntitlements.tsx` is the screen: pick a client, see
all fourteen allowances with where each came from and what is left,
record a sale from the five the ladder actually sells or from the full
catalogue, and read the grant history with the operator's name and the
invoice note on each row. There is no delete, deliberately — rows are
additive and never edited, so a mistake is corrected by granting again
and both rows stay on the record. That is the billing history.

One hazard drove the design, and it is not obvious from the API.
**A grant replaces the plan's bundle rather than adding to it**:
`allowance` ignores the bundle entirely once any active row exists.
Measured against a Basic account on 30 November, granting
`watchlist_items = 1` took the client from ten to one, with nothing
anywhere saying so. Every grant now shows the number before and after
and says plainly when it is a reduction. `test_a_grant_replaces_the_plan`
asserts the premise, so if `allowance` ever becomes additive the
warning cannot quietly become a lie in the other direction.

The client half is smaller than it looks. `entitlements.check` already
refuses with a dict carrying `used`, `limit`, `remaining` and
`resets_at` — section 2 asked for a refusal that can say "two of your
three drafts are left, and they come back on the 28th" — and
`ApiError` kept the sentence and dropped the numbers, so the promise
could not be kept. `allowanceRefusal` in `api.ts` puts the date back
on, and the two paths a client meets a limit on use it. A billing page
on a chat-first dashboard would be undoing section 1; the right place
for this is the refusal itself.

Ten mutations reverted, ten caught. One needed three attempts: the
reset-date guard matched `resets_at` anywhere in `api.ts`, where it
also appears on two unrelated types, and the TypeScript build did not
object either because the value is cast on the way in. It now reads
the field out of the one type that matters. A query-gate guard also
fired honestly in passing — the panel declared the shared `clients`
key beside a gated query, which is how one reader ends up served a
result another reader's gate excluded.

**The access record.** Section C: every read of a client's data is
written to `client_data_access` and the client may read their own at
`GET /api/v1/clients/{id}/access-log`. No page asks for it, so the
transparency the record exists to provide is not reachable by the
person it is for.

**Two admin conveniences**, both minor and both with a script or a
scheduler behind them: `POST /admin/briefs/daily/send` and
`POST /admin/watchlist/resolve`.

What this is not: a list of unfinished features. The server side of
each is built and guarded. It is a list of places where the measure
"does it work?" was answered against the API and never against the
screen, which is the same gap section 1 was written about.

## K. The first live cycle — 1 December 2026

Run against the 43 Macedonian sources in a throwaway database. **The
fetching works.** 43 of 44 answered, **zero errors**, 306 articles in
six and a half minutes, the newest published nine minutes before the
run started. 212 Macedonian, 89 Albanian, 5 English. Nothing in the
ingestion half needed fixing, which after six weeks of building on a
November snapshot was not the expected result.

Two things downstream of it did.

### `--process` read one batch and said "Done"

`python scripts/ingest.py --country mk --process` is the line in the
script's own docstring and in its cron example. It ingested 306
articles, processed **100**, printed "Processed: 100, Errors: 0", then
"Done." The remaining 206 were stored, invisible to entity mentions,
attack detection, alerts and the chat, and nothing said so.

This is the **cause of the six per cent corpus** recorded earlier in
this document. That was diagnosed as an operator having forgotten to
run the reprocess script. It was not: the documented command does this
every time it is run. `pipeline.process_unprocessed(batch_size=...)`
reads one batch, and `ingest.py` called it once. Worse, the batch is
ordered newest-first, so a standing backlog is the **oldest** articles
and they are never reached at all.

The scheduler did drain — `_drain_processing_backlog`, five batches of
200 — so production would have been less wrong than the CLI. Its copy
stopped on `processed < batch_size`, which a full batch carrying a
single failed article satisfies, so one bad article ended the drain
early.

There is one drain now, `ProcessingPipeline.drain_unprocessed`, used by
both, which counts errors toward the batch and returns `remaining`
counted after the last batch. `ingest.py` prints what is still waiting,
exits non-zero when a run that was asked to process leaves a backlog,
and only says "Done." when the corpus is actually read. A run that was
never asked to process is not judged on it.

Measured on the same 306 articles: the second pass took them from
100 processed to 306, and entities **427 → 1,207**, mentions
**720 → 2,403**. Two thirds of the intelligence on that corpus was
absent and every screen was green.

### Three copies of "how did this source do", already disagreeing

The rule lived in `scripts/ingest.py`, `scripts/scheduler.py` and
`src/api/main.py`. A source that discovered nothing and fetched nothing
was `failing` in two and `no_links` in the third. Only two took
`known_urls`, so the API copy could not tell "every link is already
stored" from "the scraper is broken" and reported the second as
`rss_only`. The same source ingested by the scheduler, by the CLI and
by the admin endpoint could be filed three different ways.

Worse than the drift: **a scraper that discovers links and extracts
none of them was `rss_only`** — a label an operator reads as a choice
somebody made. Kurir and Telma each discovered five links, extracted
none, and were reported RSS-only, so both silently dropped to feed
teasers (Kurir averaging 138 words against 400-600 for a scraped
article). Kurir is one of the partisan portals added in §A precisely
because that is where attacks start.

`src/ingestion/source_status.py` is the one rule now, with a distinct
`scraper_failing`. The admin console's attention count was an allowlist
of bad statuses, so a status nobody had thought of counted as neither
healthy nor needing an operator and simply vanished; it asks whether
the status is settled instead.

### What this says about volume

41 KB per article, measured on the November corpus. 32 of the 43
sources gave a usable publication rate from their feed timestamps:
median **59 articles a day each**, so roughly **2,500 a day**,
**100 MB a day**, **36 GB a year**. Five items per feed is a thin
sample and the outlets that matter publish fastest, so treat it as a
floor when sizing the server's disk.

### Not fixed, and why

20% of stored articles are under 100 words — three sources (Balkan
Insight, MIA, Alsat) are entirely feed teasers at 19-82 words. There is
already a policy for this: `src/search/client_articles.py` holds a
15-word floor for RSS and 40 for scraped text and flags what is short.
Whether a 25-word digest entry earns a place in a client's corpus is a
product decision, not a defect, and it is left alone.

Guarded in `tests/test_live_cycle.py` (sixteen). Nine mutations
reverted, nine caught.

## L. Notifications had no screen — 1 December 2026

`alert_notifications` has been written since the alert engine shipped,
and three routes serve it. The string "notification" appeared **zero
times** under `frontend/src`. A rule fired, a row was written, and the
client was shown their rule list. §I called this out as one of four
capabilities built on the server with no way to reach them; this is
the second of them closed.

### Probing the routes first found why it could not just be drawn

As a client, with an alert an operator had set up from inside the
client's workspace — which is how they are actually created:

| route | before |
|---|---|
| `GET /notifications/unread` | **200**, the row is there |
| `GET /alerts/{id}/notifications` | **403** |
| `POST /notifications/{id}/read` | **403** |

The listing had been widened for exactly this case and carries a
comment saying so. The other two still asked `_authorize_alert_email`
— whether the caller's own address created the alert. So the screen
drawn naively would have given a client a badge they could see and
could never clear, and a history panel that 403s.

`_authorize_alert_access` asks the ownership question the listing
asks. The alert *mutations* (deactivate, delete) deliberately keep the
stricter check: who may stop monitoring is a different question from
who may read what it found.

### The count is the match, not the sample

`articles_matched` is how many matched. `payload["articles"]` is a
sample the engine keeps, and `payload["articles_shown"]` is its
length. A card printing the sample length as the finding would
under-report what the client pays to be told — the same defect class
as a cap reported as a count, which this product has had before. The
screen says *"12 articles matched; the 3 below are a sample"* and
drops the clause when the list is complete.

### Found while walking it

The client's own Alerts page printed `JSON.stringify(alert.criteria)`
— braces, quotes and the internal `client_id` — to the person being
monitored. A rule nobody can read is a rule nobody can check. It reads
`any of: оставка, корупција` now, and `client_id` is named in the skip
list so plumbing is never shown as a condition the client set.

### What the guards cannot do

`tests/test_notifications_screen.py` (seventeen) covers the routes,
the arithmetic and the wording. Fifteen mutations reverted, **fourteen
caught**. The one that got through: wrapping the panel in
`{false ? … : null}` leaves the JSX in the file, so no source-reading
test can tell a rendered component from an unreachable one.
`frontend/tests/e2e/alert-findings.spec.ts` is the test that catches
it — and **Playwright's browsers have never been installed on this
machine**, so that spec, and the two e2e specs that preceded it, have
never run here. The flows in it were walked by hand in a browser
against the demo database instead. An e2e suite nobody has executed is
the same shape of problem as a server route nobody calls.

## M. The e2e suite ran for the first time — 1 December 2026

Playwright's browsers had never been installed on this machine, so
all three specs under `frontend/tests/e2e/` had never executed. The
owner approved the install: **539 MB**, not the ~170 MB estimated
beforehand.

The first run found four things. One is a defect a client would hit
on their own dashboard.

### A client could not select their widest coverage window

The refresh button is pulled 44px down so it shares the status
line's row instead of reserving an empty band above it. Both it and
the 7d / 30d / 90d picker are flush right, so they did not merely
share a row — at 1280px the refresh button spanned x 1210–1254 and
**90d spanned x 1216–1254**. The same pixels. `elementFromPoint` on
90d's centre returned the refresh icon.

The buttons rendered correctly, were enabled, and did nothing. No
Python test can see this and no amount of reading the CSS makes it
obvious; the e2e run reported `<header class="topbar topbar-quiet">
intercepts pointer events` on the first attempt to click.

The first fix was wrong and worth recording: making the empty bar
`pointer-events: none` with its children `auto` freed 7d and 30d and
left **90d still dead**, because the collision with the refresh
button is a layout fact, not a stacking one. The row reserves the
bar's space now. The guard that existed clicked only 7d and passed
throughout; `every control on the status row can actually be
clicked` walks the whole row and names what covers anything that
isn't reachable.

### The suite had gone stale without anyone knowing

A test that is never run cannot fail, so it rots quietly. Of fifteen
tests, two features shipped after it was written had invalidated
most of it:

- **The second factor.** On by default for staff and for the Defence
  and Campaign plans since 28 November. Four of the six demo accounts
  land on the enrolment screen, and a browser test has no
  authenticator. The `api-demo` entry in `.claude/launch.json` turns
  it off for the demo; that the defaults divert those accounts is
  `second-factor.spec.ts`'s job, not this file's.
- **The interface language.** Since 28 November a client's dashboard
  opens in the client's own language. Every assertion in the spec is
  in English. `signIn` asks for English now instead of assuming it.
- **No admin account.** `seed_demo_users.py` does not create one;
  `setup_db.py --seed` does, and the `--seed` was missing.
- **Nothing in the legal review queue**, so the audited-review
  control the test clicks did not exist. `seed_legal_references.py`
  fills it.

### A demo with no alert had ever fired

`scripts/seed_demo_alerts.py` is new. Nothing created an `Alert` or
an `AlertNotification`, so the demo's Alerts page showed rules and no
record of any rule matching — the exact state §L was about. It seeds
the awkward case on purpose: an alert under an *operator's* address
with the client's id in its criteria, and one finding whose matched
count exceeds the sample it carries.

It writes four unread findings because marking one read is a thing
the suite checks, and the suite runs under two projects against one
database. An assertion pinned to a particular unread row passes on
desktop and fails on mobile — which it did, once, and the sample-
clause assertion moved to the rule's history, where rows are not
consumed.

**Result: 40 passed, 8 skipped** (the second-factor spec, which needs
a live code source) across desktop and mobile, in about 30 seconds.
Reverting the layout fix fails three of them.

## N. The PostgreSQL branch, run at last — 1 December 2026

Nine tests had been skipped since they were written, waiting on
`NEWSINTEL_TEST_POSTGRES`. **PostgreSQL 16 was installed on this Mac
the whole time**, listening on 5432. The skip was never a missing
server; it was a missing environment variable nobody had set.

They pass. The fix recorded in `tests/test_dialect_parity.py` --
prefix-matched `to_tsquery` instead of whole-lexeme matching on an
unstemmed configuration -- was reasoned out without a server and was
correct. That is worth saying plainly, because the rest of this
section is about what the same file did not cover.

### Covering one branch is not covering the dialect

There are three places the code asks which database it is on:

| | before |
|---|---|
| `article_text_match` | tested |
| `entity_text_match` | **never tested** |
| the coverage window in `client_articles` | **never tested** |

`entity_text_match` had the same shape of defect the file was written
about. The SQLite branch matches on `search_text`, `canonical_name`
**and** `name`; the PostgreSQL branch matched on `search_text` alone.
`search_text` is a derived column — `backfill_search_text.py --force`
exists because "rows written by an older normalizer look indexed and
simply stop matching", and the deployment runbook has a step for it.
So an entity whose blob was stale or never built was **findable all
through development and invisible the day it is deployed**. Measured:
"Петровска" returned the row on SQLite and nothing on PostgreSQL. The
PostgreSQL branch reads the name columns too now.

The coverage window was written inline at the one call site that
needed the PostgreSQL form, so the two dialects' definitions of "the
last thirty days" lived in different places and nothing compared
them. One `recent_article_window` now, reached by both — which is
also what let a test compare them at all.

### Two things the measurement corrected about itself

The first fixture proved nothing. It paired a Cyrillic display name
with a transliterated canonical one to isolate the two columns, and
`search_variants` transliterates — so "Димитров" also searches for
"dimitrov" and the canonical column answered for the name column.
The mutation survived. The fixture now uses a registry row whose
canonical form is a short name, where no transliteration bridges the
two columns.

And the suite asserts a **subset**, not equality, for entities.
Chasing the above turned up a second difference pointing the other
way: SQLite's `lower()` is ASCII-only, so `ILIKE` on a raw Cyrillic
column is case-sensitive there and is not on PostgreSQL. `lower()`
of "Собрание на Република Северна Македонија" comes back unchanged on
SQLite and lowercased on PostgreSQL. That cannot be fixed from here
and does not need to be: the direction that matters is that
**production must never find less than development**. Equality is
still asserted where the blob is current, so the two cannot quietly
drift.

Five mutations reverted, five caught. The suite is 37 tests now,
none of them skipped when the variable is set.

## O. The access record has a page — 1 December 2026

Section C keeps `client_data_access` so that "a political account
asking who at your company opened my file should not have to ask a
person". `GET /clients/{id}/access-log` has served it ever since and
no page called it, so the answer stayed in the database. This is the
third of the four capabilities §I found built and unreachable.

### Showing the record as it comes would have been useless

Measured on the demo account before writing anything: **676 recorded
reads, every single one the client's own** — four per page load
across five routes. A staff read would be one row in several
hundred, and past the 500-row cap not returned at all.

So the endpoint takes `scope=others`, and reports `own_total` and
`others_total` separately. The page asks for `others` and renders
the client's own activity as one line: *"You opened your own account
232 times. Those are recorded too."*

`actor_role` was already indexed with a comment saying it exists "so
a client can tell staff reads from their own" — the column was
right, the endpoint just never offered the filter.

### And the filter was wrong in the way SQL is wrong

`user_id != me` is not the complement of `user_id == me`. A row with
no user — exactly what a refused attempt by somebody who never
authenticated looks like — compares NULL and is dropped by both.
Measured: of the two reads worth showing, the first version returned
the staff read and silently lost the refused one, which this
endpoint's own docstring calls "the whole value of keeping the
record".

### Routes are not words

The record stores `/api/v1/clients/{client_id}/briefs/daily`, which
is right for an audit trail and wrong to show a client: it is how we
fetched the thing, not what somebody opened. The page says *your
daily brief*, in all three languages, and anything it has no words
for still appears as a read of *your account* rather than vanishing.

### Where it lives

Its own entry at the foot of the client's navigation, not folded
into another page. A record of who read your file that is only
reachable by knowing where to look is not transparency. Adding it
there made `tests/test_client_nav_access.py` fail on the way in —
a page in the nav with no query enabled for it is precisely the
drift that test exists to catch, and it caught this one.

Guarded in `tests/test_access_record.py` (twenty-four) and
`frontend/tests/e2e/access-record.spec.ts` (four). Eleven mutations
reverted, eleven caught; the browser test separately catches the
unreachable-render case that no source-reading test can see.

`tests/test_fixtures_travel.py` caught the new fixture pinning its
timestamps to a literal 1 December, which is the "tests that expire"
defect this suite already has a guard for — written because five
tests once passed on the day they were written and failed nine days
later. It builds them from `utc_now()` now.
`scripts/seed_demo_access.py` writes a staff read and a refused
attempt into the demo, because nothing else ever does.

## P. The conversation survives a reload — 1 December 2026

`chat_conversations` and `chat_messages` have been written since the
chat shipped, and two routes serve them. Neither had a caller. The
conversation id lived in React state, so a reload lost it and the
next question opened a **new** conversation. Last of the four
capabilities §I found built and unreachable.

The signature was in the demo database: **twelve stored
conversations, eleven of them the same question with exactly two
messages** — one per page load, none of them reachable again. A
client asking three questions over a week had three orphaned threads
and an empty page every morning.

The fix is smaller than it sounds, because the server already
returns the whole conversation with every answer: within one visit
the thread was complete. What was missing was the first read. On
arrival the page now lists the client's conversations, fetches the
most recent, and renders it through the same path a live answer
takes — one `history`, not two renderers that drift.

### Three things that only showed up by doing it

**The page went blank.** The conversation query was declared above
`activeClientId`, which TypeScript did not catch because the use is
inside a closure, and the whole dashboard failed with a temporal
dead zone error. A typecheck and a passing suite both said it was
fine; opening the browser said otherwise.

**The restored answer cited a source it could not show.** The
assistant turn says "S1" because that is what was written at the
time, and citations were read only from this session's answer — so
after a reload the marker pointed at nothing and clicking it did
nothing. The stored turn carries its own `citations`; the last
assistant turn supplies them when there is no live answer.

**The starters stopped appearing, which broke three browser tests.**
They render only on an empty thread, and the whole point of this
change is that the thread is rarely empty. A test that clicks one
passes against a fresh database and times out ever after. They type
the question now.

Guarded in `tests/test_chat_history.py` (seventeen) and
`frontend/tests/e2e/chat-history.spec.ts` (four). Eleven mutations
reverted, eleven caught — three of the guards had to be rewritten
first: two matched a *name* (`setRestoredThread`, `resumedFor`)
where the behaviour was a specific call, and one sliced the wrong
block and read the other restore path's call instead of the one it
meant to check. Deleting the arrival restore leaves all seventeen
pytest guards green and fails three of the four browser tests.

## Q. A client can change what they watch — 1 December 2026

Section E has the person signing up pick what to follow, and the two
routes were opened to a client's own token on 29 November so
onboarding could finish without an operator. Then the only form that
calls them stayed in the staff console, so **from the second day on
a client wanting to add a name had to ask somebody to type it.** The
server was ready; the page was not.

`frontend/src/watchlistEditor.tsx` is the page, beside the dashboard
in the client's navigation because the two are one thing: the list
decides what the dashboard is about. Search the registry, watch,
stop watching, and ask for a name the registry does not hold —
because the registry is curated, so "not found" means "nobody has
added them yet" and not "this person does not exist".

### The sentence at the cap was wrong for two of three features

Adding is capped by the plan, and the refusal is the only thing a
client reads at the moment they are stopped. One template was shared
by every stock feature and had been written for the watchlist:

> You are following 7 **things you follow**, which is all your plan
> includes. Remove one, or add more.

A stutter on the watchlist, and plain wrong on cases — you do not
*follow* a saved case. And "Remove one, or add more", said in the
same breath as a refusal to add, means either more of the thing or
more allowance.

It reads *"You have 7 … Remove one, or ask us to raise the limit"*
now, which is true of all three. The sentence moved into
`at_limit_message` so a test can read the thing the client reads: the
first version of that test built the sentence itself and asserted on
its own construction, which passes whatever the product says.

### Found by restarting the server

The corrected sentence did not appear in the browser. The API had
been running since before the edit, so the page was showing the old
refusal while the source held the new one — the kind of thing that
looks like a failed fix and is a stale process. Restarting the
preview showed the right sentence. Worth remembering before
concluding a change did not work.

Guarded in `tests/test_watchlist_editor.py` (twenty-two) and
`frontend/tests/e2e/watchlist-editor.spec.ts` (four). Eleven
mutations reverted, eleven caught — one mutant had to be rewritten
first because `_enforce_plan_limit(db, client, "watchlist_items")`
appears **twice** in `main.py` and the mutation was deleting the
other one, in the entity-request route. Two call sites, one of which
a test for the first would never have covered.

### And the guard that fired was measuring the wrong thing

`test_a_query_key_is_declared_in_one_place` failed on this change.
It exists for a real defect — a panel moving into its own file and
leaving a second `useQuery` behind, so the same key is declared with
two different gates and which wins depends on which mounts first.
Three were found that way.

But it matched any `queryKey:` within four hundred characters of an
`enabled:`, and the editor asks the dashboard to reload after the
watchlist changes:

```ts
queryClient.invalidateQueries({ queryKey: ["client-dashboard", clientId] });
```

An invalidation is not a declaration — it is how one component
correctly tells another's query to refetch, and the guard's own
docstring says it means declarations. It reads the nearest enclosing
call now and counts only `useQuery`. Verified both ways: adding a
second `useQuery` for `client-dashboard` still fails it.

**This closes §I**: all four capabilities that were built on the
server with no way to reach them now have pages.

## R. The free brief has a page — 2 December 2026

Section 5: "a weekly what-happened-with-sources that a reader can
forward is the cheapest way this product gets its next client, and a
newsletter behind a login is not forwarded." The endpoint has been
deliberately unauthenticated since it was written and
`POST /briefs/weekly/subscribe` sat beside it with nobody to call
it, so **the one free thing had no door**: the subscribe handler's
own error message pointed a reader at `/api/v1/briefs/weekly`, which
answers with JSON.

Less was missing than the roadmap said. Confirming and
unsubscribing already answer with real pages, server-rendered in the
subscriber's own language, with RFC 8058 one-click handled and a GET
that deliberately does not unsubscribe (a mail provider's link
scanner would otherwise do it on the reader's behalf). What was
missing was the front: `/brief`, checked before the invitation,
before the second factor and before the login screen, because a
reader has none of those.

### The schema refused my first version, correctly

`BriefSubscribeRequest.consent` is required, must be true, and has
**no default** — "a pre-ticked box is not consent under the ЗЗЛП any
more than it is under the GDPR, so a form that forgets it fails
loudly here instead of signing somebody up quietly." My page sent a
*notice* — a sentence under the form saying what would happen — and
got a 422. It asks now: an unticked box, a submit that stays
disabled until it is ticked, and `consent: true` typed as the
literal in the API client so a caller that omits it fails to
compile.

### What a reader is told when email is off

`SMTP_ENABLED` is false until a test send, which is the state every
fresh deployment is in and what the runbook tells you to keep. The
server answers 503, and the page says so: *"Email is not switched on
yet, so nobody can be subscribed. The brief above is the whole thing
— it is free to read and to forward."* A generic "could not sign you
up" would be the wrong thing to say to the first reader this product
ever has. 429 gets its own sentence too.

A 404 from the brief endpoint means none has been published yet and
says so; anything else means we could not look. Collapsing the two
would tell a reader the thing does not exist.

### Measured while building it

A brief composed on the demo returned a headline, four articles and
**zero stories**, and the opening said so honestly: "none of them
has been grouped into a story yet. Nothing below is missing from the
week; the grouping has not run." That sentence is right and it said
"4 **article(s)**" — a developer's plural in the first line a reader
of the free brief sees. Fixing the noun alone would have produced
"1 article were", so the count and the verb are chosen together.

An existing test had the old string pinned, which is how a wart
survives: `test_collected_but_ungrouped_says_the_grouping_has_not_run`
asserted `"500 article(s) were collected"` while actually caring
only about which of the two silences it was. It asserts the readable
sentence now, and that `article(s)` does not appear at all.

### What is still English

**The brief's own prose is composed server-side and is not
translated.** The page chrome is in all three languages; the
headline, the opening and the disclaimer are not, so a Macedonian
reader gets a Macedonian page wrapped round an English brief. The
i18n note in `frontend/src/i18n.ts` draws that line deliberately for
model-written prose — but the weekly brief's sentences are
templates, not model output, and the daily client brief was moved
into `src/phrasebook.py` in §D for exactly this reason. **The weekly
brief should follow it.** That is the next piece of work on this
page and it is not done.

### The typecheck was checking nothing

The release gate failed this change on the frontend build, with
duplicate `WeeklyBrief` and `WeeklyBriefStory` declarations — the
types already existed and the staff console was already using them —
plus six more errors.

`npx tsc --noEmit` had been run in `frontend/` after every edit all
day and reported clean every time. `frontend/tsconfig.json` is a
solution file: `"files": []` and two references. A bare `tsc` has no
inputs, compiles zero files, and exits zero. It cannot fail, which
makes it worse than no check at all — it is a reason not to run the
real one.

The real one is `npm run build` (`tsc -b && vite build`), which the
release gate runs. Guarded in
`tests/test_deployment_config.py::TestTheFrontendCheckActuallyChecks`.

Guarded in `tests/test_public_brief_page.py` (twenty-one) and
`frontend/tests/e2e/public-brief.spec.ts` (four, run signed out).
Thirteen mutations reverted, thirteen caught after anchoring two
guards that matched a string appearing elsewhere in the same file —
`useState(false)` also matched the sending flag, and `story.lead_url`
also matched the href below the condition it meant to check. The
browser test had the same fault from the other side: it asserted no
button named "Sign In", and Playwright matches a role name as a
case-insensitive substring, so the page's own "Already a client?
Sign in" link satisfied it. It asserts on the password field now.

## S. The free brief reads in the reader's language — 2 December 2026

§R left this open and named it: the page chrome was translated and
the brief's own prose was not, so a Macedonian reader got a
Macedonian page wrapped round an English brief.

### Most of it was already translated, in the wrong place to find it

`src/delivery/brief_email.py` has carried the opening, the spread
line, the disclaimer and the month names in all three languages
since the newsletter shipped, and has been **sending** them. The
page simply never called any of it.

A first pass here added a second copy of those sentences to
`src/phrasebook.py` — and the two immediately disagreed: the email
says `портал`, the new copy said `медиум`, the same line in the same
product. That was reverted. `src/intelligence/weekly_brief_text.py`
renders through the email's table, and the phrasebook keeps exactly
one new key: the **headline**, which nothing had translated because
the email's subject is its own sentence.

### And the table had a hole that was shipping

`opening_sentence` returned the stored English whenever there were
no stories — both silences, the collection gap and the grouping not
having run. So on any week the clusterer had not run, **every
subscriber already received one English sentence in an otherwise
Macedonian message.** The page would have inherited it. Both
branches are in the table now, with the singular and plural the
language needs, which fixes the email as well as the page.

### Rendered on the way out

A subscriber's language is a column on `brief_subscribers` and the
public page has a switcher, so the language is not known when the
brief is written. Composing three copies and storing them would also
mean a wording fix reached only briefs written after it. The
endpoint takes `?language=`, the stored payload stays exactly as it
was, and the rendered prose is laid over it — so the story titles,
which are the outlets' own headlines, and the citations come through
as collected. The page re-fetches when the reader switches, because
switching only the chrome is the bug being fixed.

Guarded in `tests/test_weekly_brief_language.py` (twenty-six),
including that the page and the email produce the identical
sentence and that the phrasebook does **not** hold a second copy.
Ten mutations reverted, ten caught.

**Still unreviewed.** These are Claude's translations, like the rest
of §D, and `docs/OWNER_ACTIONS.md` 6f is where a speaker reads them.
The `портал` / `медиум` question is a real one for that review: the
corpus includes two television stations, and `портал` means a news
website.

## T. Publishing the brief, from a screen — 2 December 2026

§R gave the free brief a reader and, in doing so, made a new
instance of the gap §I is about: composing it, counting the list and
sending it were three tested routes with no caller, so **the only
way to put a brief on the public page was a `curl`.**

`frontend/src/adminNewsletter.tsx` is the panel: how many have
confirmed, write this week's brief, dry run, send.

### The send is the one control that reaches a stranger

Everything else in this product shows an operator something. This
puts a message in somebody's inbox and cannot be undone. The server
already defaults `dry_run` to true for exactly that reason and
composes every message in full on a dry run — headers,
per-recipient unsubscribe tokens, both bodies — so what it reports
is what would go out.

The screen keeps that shape rather than undoing it. The real send
**is not rendered at all** until a dry run has returned a number
greater than zero, the button carries that number, and writing a new
brief, a failure or the send itself disarms it again. `dry_run` is a
required argument in the API client rather than a defaulted one, so
a caller that forgets it does not compile.

### "0 would go out" is not an answer

With a confirmed subscriber on the list, the first dry run reported
zero and said nothing else. The reason was in the response the whole
time — `skipped_reason: "disabled"`, because `SMTP_ENABLED` is off —
and the panel was throwing it away. Every reason the server can emit
now has a sentence, and a test reads the reasons **out of
`brief_email.py`** so a new one fails here rather than reaching an
operator as a bare word.

A failed read of the list says so rather than rendering as an empty
list, because sending on the strength of a failed read is the one
mistake here that cannot be taken back.

### What the route deliberately does not do

`GET /admin/briefs/weekly/subscribers` returns counts by status and
no addresses: "nobody needs a route that prints a political
newsletter's subscriber addresses, and a route that exists is a
route that leaks." The panel says so on the screen, and a test
fails if the query ever selects an email column.

Guarded in `tests/test_newsletter_panel.py` (twenty-three). Ten
mutations reverted, ten caught, after three guards had to be made
exact: one counted `setArmed(false)` across the file and passed with
one of four deleted, and two matched a string that appears in both
the dry-run and the sent branch, so emptying one of them passed.

### The rest of them — 2 December 2026

`frontend/src/adminMaintenance.tsx` takes the three that matter:
recanonicalise the entity table, attach registry entities to
watchlist names, and send today's client briefs. Two of those are
the ones the project notes say to re-run after a registry change —
work somebody was expected to remember, with no reminder and no way
to do it. The entity review queue's size is on the same panel.

**One implementation of "look before you change it."** Four routes
now share the shape — the weekly send, the daily send,
recanonicalise and watchlist resolve — and each server default is
deliberate and documented ("rewriting the column every lookup
depends on is not something to discover afterwards"). A screen
undoes all of that by wiring one button to the apply call, so
`frontend/src/dryRunAction.tsx` is the discipline in one place: the
preview is the ordinary path, the real run is **not rendered** until
a preview has counted something, and a failure or a new preview
takes it away again. `adminMaintenance.tsx` holds no arming logic of
its own, and a test fails if it grows any.

### The build is the instrument now

The first draft of the four response types invented four fields
that do not exist and missed six that do. They were corrected
against the running API, and then the build caught a fifth mistake:
the daily send has no `skipped_reason` — it reports
`skipped_no_address` and `skipped_opted_out` per client, which is
more useful, because an address missing and an opt-out are
different problems and an operator can fix one of them.

Thirteen mutations reverted, thirteen caught, after two guards were
made exact: one asserted a JSX prop that is rendered inline, and the
backtick check matched anything between double quotes — which in a
`.tsx` file is mostly JSX — and failed on five of its own matches.

### Still without a button

`POST /admin/clients/{id}/daily-brief` (one client rather than all),
`GET /admin/legal/review-queue`, and editing or deleting a Facebook
page monitor. Nobody is blocked on any of them.

## U. The deployment came up unusable — 2 December 2026

Docker is not installed on this Mac, so the stack has never been
built and the first `up` on a server is the first time the compose
graph runs. That makes anything testable *without* Docker worth
testing before money is spent on a box. PostgreSQL 16 is installed
here, and the Python half of the stack does not care whether it is
in a container.

So: an empty database, the API booted exactly as the compose file
boots it, and then the only question that matters — what could a
person actually do with this?

| | |
|---|---|
| Tables | 42 |
| Stamped at | `c7f2a914be05`, the head |
| Users | **0** |
| Sources | **0** |

The schema was perfect. Nothing else existed. `POST
/api/v1/auth/login` with the credentials from `.env.production`
returned **`401 Invalid email or password`** — which is the message
you get for a typo, on a password nobody had typed, so the first
thing anyone does is go and check the password. And the scheduler,
running on its fifteen-minute clock, would have read a list of zero
sources forever, logging a quiet night that looked exactly like a
quiet night.

`validate_env.py --strict --check-db` — the verification step
`docs/DEPLOY_VPS.md` itself tells you to run — reported the
deployment healthy. It checked that the database answered `SELECT
1`. It had never been asked to check whether anyone could sign in.

The seeding was not missing. `scripts/setup_db.py --seed` has
created the administrator and loaded the sources since the
beginning. Nothing ran it, no container mentioned it, and the
runbook went straight from `up` to "sign in as the seeded admin" —
an account that did not exist. Work somebody was expected to
remember, again, except this time nobody had been told to remember
it.

### A step nothing can start without

A one-shot `bootstrap` container now runs before anything serves
traffic, and both the API and the scheduler declare
`service_completed_successfully` on it. It creates the schema on an
empty database, loads the 44 configured sources, and creates the
administrator. Same boot, after:

```
Schema created and stamped at c7f2a914be05.
Sources: 44 added, 0 already configured.
Administrator created: owner@example.invalid
Ready: 1 administrator(s), 44 active source(s).
```

and the sign-in returns `200`.

It is idempotent, because it runs on every `up` and almost none of
those are first runs. One thing it deliberately does **not** do:
re-apply `SEED_ADMIN_PASSWORD` to an administrator that already
exists. If it did, every redeploy would hand the live deployment
back to whatever that file says on that box — and on a box where it
was copied from the template, it says `ChangeMe123!`.

On a database that already has tables it creates nothing, checks the
schema against the models, and **stops** if columns are missing,
printing the repair command. That refusal blocks the API from
starting, which is the point: serving over a schema that is missing
the columns four shipped features read is the failure this project
has already had once, and it does not announce itself.

### The command it printed could not be run

First draft printed `python scripts/repair_schema.py --apply`. On
PostgreSQL that script **refuses** — it cannot copy a file to make a
backup, and it is right not to proceed without one. So the
deployment, which is PostgreSQL, would have been handed a command
that can only fail, printed directly beside the problem it was
meant to fix. That is precisely the mistake four admin panels made
with hard-coded Windows paths, fixed in §I. The hint reads the
dialect now and names `--snapshot-taken`.

### Two more that would have bitten on day one

**The dashboard was on Caddy's port.** `.env.production.example` set
`FRONTEND_PUBLIC_PORT=80`. Caddy needs 80 for the ACME challenge and
the HTTPS redirect, and two containers cannot bind one host port —
so the documented deployment could not have obtained a certificate.
There was already a guard called `test_nothing_else_wants_port_80`.
It split the mapping on `:`, which cuts
`${FRONTEND_PUBLIC_PORT:-8080}` in half and yields `-8080}` as the
"host port", then compared that to `"80"`. Never equal. It had
passed on every input it was ever given, including the one it
existed to reject — and it checked the compose default anyway, not
the env file that overrides it.

**`SCHEDULER_NO_EMAIL=false` switched email off.** The compose
command used `${SCHEDULER_NO_EMAIL:+--no-email}`, and `:+` expands
for any non-empty value. The scheduler reads the variable itself
now, as a boolean.

### Four copies of password hashing

The bootstrap needed to hash a password. There were already four
implementations — the API's, and one each in `setup_db.py`,
`seed_demo_users.py` and `create_pilot_client.py` — agreeing by
luck rather than by construction, each typed out again with the
same algorithm and iteration count. Adding a fifth was not
acceptable, so they became one, `src/api/passwords.py`.

The failure that duplication invites is quiet in exactly the way
this whole section is about: a script writes a hash the API cannot
verify, nothing raises, and the account rejects the correct
password — indistinguishable, from the outside, from a typo.

### Still unproven

No container has ever been built. The Dockerfiles, the Caddy
overlay and the compose graph remain untested, and the first deploy
is still the first run. What is now true is that the part that can
be checked from here has been, against the real database engine
production uses.

### It was built, and it came up — 4 December 2026

All four images built on the first attempt and the compose graph did
what it was designed to do: `db` healthy, then `bootstrap`, and only
on its clean exit did `api` start. The bootstrap printed `Ready: 1
administrator(s), 44 active source(s).` Both DuckDNS names answer
over HTTPS with Let's Encrypt certificates, the seeded administrator
authenticates with 200 and a wrong password with 401, and the login
response carries `second_factor_setup_required: true`.

So the fix above holds under the thing it was written for.

## V. The deployment check printed the database password — 4 December 2026

Running §5 of the runbook on the live deployment, `repair_schema.py
--apply` opened with:

    database: postgresql://newsintel:<the real password>@db:5432/newsintel

Six scripts printed `settings.database_url` unmasked:
`repair_schema.py` (twice), `seed_demo_articles.py`, `setup_db.py`,
and the error paths of `backup_database.py` and
`restore_database.py`.

**Why it survived every test.** In development that string is
`sqlite:///data/newsintel.db`. There is no password in it, so there
was nothing to leak and nothing to notice. The defect only exists on
the dialect that only production uses — the same blind spot that
produced the schema-repair refusal and the port-80 collision, and the
third time this project has shipped something that is correct on
SQLite and wrong on PostgreSQL.

It is also a textbook instance of the recurring class: the thing
printed was *adjacent* to the thing wanted. Every one of those six
lines wanted to say **which database** it was about to touch. The
host, port, user and database name say that. The password never did.

**The fix.** One helper, `src/operations/dsn.redact_url`, used at all
six sites. The guard does not list those six: it walks the AST of
every script under `scripts/`, finds f-strings interpolating a
connection string into `print`, and fails on any not wrapped — so the
seventh script is caught before it ships. Mutation-verified by
stripping the call at each of the five files in turn; each was
caught.

The first draft of that guard matched any attribute named `url` and
flagged two scripts that print the web page they just fetched. A
guard that fires on the wrong thing is the same defect wearing a test
suite, so the matcher now distinguishes a bare `url` local and
`database_url` from `response.url`.

**What it cost.** The live Postgres password was disclosed in a chat
transcript and had to be rotated. Nothing else: the database is not
published to the host or the internet by the compose file, so the
exposure was to the transcript alone.

### The guard was built on spelling, and leaked the second password

Twenty minutes later, `backup_database.py --dry-run` printed the
*new* password. The guard above had been written around how the
variables are spelled, and missed two shapes:

* `print(" ".join(command))`, where `command` is a list holding the
  DSN. Not an f-string, so the AST walk never looked at it.
* `print(f"... {restore_url} ...")`. An f-string, but the name
  pattern knew `database_url` and a bare `url`, and `restore_url` and
  `dump_url` are neither.

So the guard matched the examples it was written from rather than the
property it was meant to enforce — which is the same mistake as the
port guard that split on `:`, and the Caddy guard that read source
text instead of output.

It now propagates taint from where a DSN enters a script, through the
operations that carry a string along (f-strings, concatenation,
`.replace()`, `str()`, list building, `" ".join()`) and **not**
through arbitrary calls. Three wrong versions preceded the working
one, each over-broad in a different way, and all three were caught
only because the guard named scripts that obviously print row counts:

1. tainting the target of every assignment, not only tainted ones;
2. seeding the roots with a bare `url`, which is a connection string
   in five scripts and a web address in a dozen;
3. propagating through any call, so `engine = get_engine(url)` made
   `engine` a secret, and then `session`, and then every count.

A guard with 40 false positives gets deleted by the next person. That
is a failure mode, not a safe default.

**Also fixed: the password was in `argv`.** `backup_database.py` and
`restore_database.py` passed the DSN to `pg_dump`/`pg_restore` as a
command-line argument, where any user on the machine can read it out
of `ps`. `split_password()` now takes it out of the URL and it goes
through `PGPASSWORD` in the environment. A second guard fails any
`subprocess` call whose argument list is tainted.

### The backup the runbook tells you to take could not run

`CLOUD_DEPLOYMENT_RUNBOOK.md` says to run
`exec api python scripts/backup_database.py --label before-change`
before a risky operation. The api image had no `pg_dump`, so the
script printed the command it would have run and exited 1. The
backup step you were told to perform before the dangerous thing was
the one step that never happened.

`postgresql-client` is now in the image. The guard for it initially
searched the Dockerfile for the package name and passed with the
package deleted, because the comment explaining why it is there also
contains the word. It now parses the `apt-get install` line. That is
the fourth instance of the same class in one day, three of them in
guards written to catch the first.

### The backup restored cleanly in exactly nobody's imagination

Installing the client was not enough. Debian 13 ships PostgreSQL
client **17**; this compose file runs server **16**. `pg_dump` 17
writes `SET transaction_timeout = 0` into the dump prologue, and 16
has never heard of that parameter:

    pg_restore: error: unrecognized configuration parameter
                       "transaction_timeout"

The backup had reported success. The file was 1.8 MB and looked
entirely healthy. It could not be restored into the server it came
from, and the only way to learn that was to try.

This is the sharpest form of the thing `docs/DEPLOY_VPS.md` has said
since the beginning — *a backup nobody has restored is a hypothesis*
— and it took fifteen minutes to go from writing that sentence to
being caught by it.

**The fix** pins the client to the server's major version from PGDG
(`ARG PG_MAJOR=16`), and `tests/test_deployment_config.py` fails if
the Dockerfile's pin and the db image in
`docker-compose.production.yml` ever disagree — in either direction,
so bumping the server alone is caught too.

**The real safety net** is in `backup_database.py`: it now compares
`pg_dump --version` against `show server_version` and refuses to
write a dump on a major-version mismatch, naming the package to
install. A backup that fails loudly now beats one that fails quietly
later. `--allow-version-skew` overrides it.

Its version parser got this wrong first, too: it read everything
after the last `)`, which for `pg_dump (PostgreSQL) 17.12 (Debian
17.12-0+deb13u1)` is the empty string. It returned None, the
comparison was skipped, and the check protected nothing while
appearing to pass. A version check that cannot read a version is
precisely the failure it exists to prevent.

**Proven, finally.** With the client pinned, a dump taken through
`backup_database.py` restored into a throwaway database with
`users 1 == 1`, `sources 44 == 44`, `tables 42 == 42`, a live
administrator carrying a real `pbkdf2_sha256` hash, and the live
database untouched.

The first run of that proof reported three MISMATCHes on values that
were in fact equal. Its query helper redirected `2>&1`, so each count
came back as Docker's "the attribute `version` is obsolete" warning
with a digit on the end. The outer filter stripped the warning from
what was *displayed* and not from what was *compared*.

That is the same shape as everything else here — a check reading
something adjacent to the thing it is about — and it is the reason
the script now refuses any count that is not digits, and the
`version:` key is gone from both compose files. Six instances in one
day, five of them in the checking rather than the code.

## W. The product collected 1002 articles and processed 14 — 4 December 2026

Forty minutes after launch, ingestion was working beautifully: 41 of
44 sources returning, 1002 articles stored, duplicate detection
behaving. **14 of them had been processed.** 1.4%.

    ingestion_failed: StringDataRightTruncation
    value too long for type character varying(500)
    INSERT INTO entity_mentions (... context_snippet ...)

`EntityRegistry.context_for_span` built the snippet as
`context[:limit] + "..."` with `limit=500`, and
`EntityMention.context_snippet` is `String(500)`. The cap was set to
the column width and then three characters were added on top of it.
Every snippet long enough to need trimming was too wide for the
column it was trimmed to fit.

The same file gets this right elsewhere: `_compact_url` checks
`len > 95` and returns `text[:92] + "..."`.

### Why 2340 passing tests did not notice

**SQLite does not enforce `VARCHAR` length.** It stores 503
characters in a `VARCHAR(500)` without a murmur. The entire suite
ran on SQLite.

This is the seventh SQLite/PostgreSQL divergence this project has
hit, and the first that damages the product rather than the deploy.
The others broke something visible on day one. This one let the
product run, look healthy, report `0 errors` from
`validate_env --strict --check-db`, and quietly process 1.4% of what
it collected.

It may also be the answer to an older question. The entity and chat
evals were run against a corpus that was 6% processed and nothing
ever explained why. That corpus was SQLite, so it cannot have been
*this* failure — but "processing stalls and nothing reports it" is
now a known shape with a known cause, and the eval baselines deserve
re-reading once the corpus is whole.

### One sentence cost two hundred articles

`process_unprocessed` caught per-article exceptions and then
committed **outside** the `try/except`. A failed flush leaves the
session needing a rollback, so the recovery commit raised
`PendingRollbackError` from outside the guard and aborted the batch.
One unstorable sentence therefore cost 200 articles per cycle,
forever, because the same articles came back next cycle.

The commit is inside the guard now, after a rollback. Proven against
real PostgreSQL with article 3 of 5 rigged to poison the session: 4
processed, 1 recorded with its error.

### The gate was green because it only tested half the product

The real finding. `scripts/release_gate.py` runs `pytest -q`, which
runs on SQLite. Every test of the PostgreSQL path skips without
`NEWSINTEL_TEST_POSTGRES`. So the gate printed

    PASS Python regression tests

with **2340 tests passing and the production dialect untested**. The
suite reported `27 skipped` and nobody read it as "the database
production runs on has no coverage".

With the variable set, the suite is `2393 passed, 0 skipped`. Those
27 tests had never run.

The gate now fails without it, `--skip-postgres` to opt out
explicitly. This is the same defect as everything else in sections U
and V — a check verifying something adjacent to what it claims — but
promoted from one test to the release process, where it covered for
all the others.

## G. Small things that are already there

Multiple users per client (`User.client_id`), so party seats work; per-seat
pricing just needs a count. PDF export of briefs, packs and dossiers
exists. The chat-first layout is naturally usable on a phone. YouTube
comments on the TV stations' own channels are available with an API key at
no cost (measured 20 November) and are the one legitimate comment stream
on the table today; parked at the owner's request.

## H. Facebook: buying the data instead of collecting it

The owner's question: is there a company or service that can supply this?
Yes. The Apify marketplace lists several Facebook comment scrapers priced
between **$0.25 and $1.50 per 1,000 comments**, replies included on most,
and Bright Data sells Facebook datasets (pricing not public in this
search). For ten pages posting five times a day with a hundred comments
each — 5,000 comments a day — that is **$1–8 a day**. Sources at the end.

What buying changes: the account at risk is the vendor's, not the
owner's; the method is the vendor's problem, not something this product
has to state; and after *Meta v. Bright Data* (N.D. Cal., January 2024) a
vendor collecting logged-out public data has a defensible position. What
it does not change: the data is still not from Meta's API, so a client
cannot be told it is; and the vendors' own methods are undisclosed, which
is a different matter from being clean.

The owner intends to have the personal-account bot built elsewhere and run
in parallel. On the claim that a slow, human-paced session will not be
suspended: nobody outside Meta can say how their detection weighs a fixed
daily schedule, the same pages every day and a browser under automation.
It may run for months; it may not. The vendor route is cheaper than the
owner's time either way and puts the suspension on someone else's
account.

What this side builds regardless of where the data comes from: the
`comments` table exists; a comment importer, comment authors as review-gated
entities, and comments feeding attack review are the same work for a
vendor feed, a client-granted Page, or anything else, and will be built for
the first of those that produces data. The collection bot itself will not
be written or debugged here.

---

# Handoff for the next session

The owner used this model for the analysis and will continue building with
Claude Opus. Everything needed is in files, not in this conversation:

- **This document** — verdicts, build order, pricing, and the gaps above.
- `docs/DEMO_FINDINGS.md` — the three defects found and fixed on 19–21
  November, including why spaCy is being replaced.
- `docs/OWNER_ACTIONS.md` — what only the owner can do (hosting, secrets,
  AI key, counsel, Facebook Tier 1, NER models).
- `docs/IDEA_BACKLOG.md` entry 5 — the Facebook routes with measurements.
- Memory files in the Claude Code project memory: `product-direction-nov-2026`,
  `ui-not-ai-generated`, `facebook-collection-stance`.

**First task for the next session: entitlements** (§2). Replace
`SubscriptionPlan`-driven limits — `_plan_limits`, `_enforce_plan_limit`
and `_enforce_plan_feature` in `src/api/main.py` — with the two tables in
§2, a `_consume(feature)` that raises the existing 402 with the upgrade
offer, and an operator toggle in Admin. Keep the enum as the starter bundle.
Then source coverage (A), then Haiku extraction with an eval set first (F,
§3), then the frontend (§1). Entitlements, source coverage and the
entity eval are done; the Haiku arm is built and waits on a key.

## Sources

Facebook data vendors (Apify marketplace listings; prices as listed on 26
November 2026):
[$0.25/1k](https://apify.com/dami_studio/facebook-comments-scraper),
[replies and reactions](https://apify.com/topapi/facebook-comments-scraper),
[another listing](https://apify.com/apt_marble/facebook-comments-scraper),
[another](https://apify.com/luzivanlt/facebook-comments-scraper),
[AnyAPI, $1.20 per 1,000 requests](https://getanyapi.com/api/facebook/post-comments).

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
