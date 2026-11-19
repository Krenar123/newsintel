# NewsIntel Idea Backlog

Four entries. Three ideas were raised on 16 November 2026 and parked until
there are enough details to build them; the fourth, Assembly ingestion, was
added on 17 November after checking a journalist's tip and turned out to be
the one ready to go first. Nothing here is started. Each entry records what is
already in the codebase, what was actually checked rather than assumed, and
the specific questions that have to be answered before work begins.

This file is a to-do list, not a commitment or an order of work.

---

## 1. Story Composer For Journalists

**Status:** parked, needs product decisions
**Shape:** a paid add-on for the journalist tier, not part of the base product

### Why it is on the list

A working journalist wants to produce the piece inside NewsIntel rather than
on their own site. Today the product takes a reporter all the way to the point
of writing and then stops: it verifies, it sources, it connects, and then they
leave.

### What already exists

This is not a from-scratch feature. Everything a draft needs is already
computed and already in one payload:

- `src/intelligence/verification.py` — which stories rest on a single outlet,
  which were independently carried, ranked weakest-confirmation first.
- The citation pack — `[S1]`-style labels with outlet, date and original URL.
- Story clusters, entity connections, timelines, attack-language categories.
- `src/intelligence/drafting.py` — deterministic text generation that works
  with no model configured, plus the grounded-AI path in `grounded_ai.py`.

What is missing is the step that carries all of it into text and keeps it
attached.

### The principle that makes it different from a generic AI writer

The product vision's core rule is that the system must not invent facts, and
the journalist workspace already warns in its own words: *treat platform
summaries as research navigation, not as publishable copy*. The composer has
to hold that line, which rules out "generate an article, journalist signs it".

So: **the journalist writes; the app supplies and enforces.**

- The composer opens with a scaffold, not prose: the established facts in
  order, each one carrying its source, date and URL as structure rather than
  as a footnote the writer can delete by accident.
- The verification verdict travels with the claim. A story the desk marked
  `confirm_first` enters the draft carrying that mark, and export cannot
  quietly drop it.
- Remove a source and the claim it supported changes state visibly.
- Nothing publishes itself. A named human signs.

That last set is the thing a word processor cannot do, and it is the reason a
newsroom would pay for this rather than use any general writing tool.

### Open questions — answer these before any code

1. **Where does the finished piece go?** The journalist does not want to write
   on his own site. Does he want NewsIntel to export clean HTML/Markdown that
   he pastes somewhere, or to host and publish the page itself? These are very
   different products, and the second one makes us a publisher.
2. **Who signs off?** A solo reporter, or a reporter plus an editor step?
   An editor step means a review state, a diff and an audit trail.
3. **Which languages?** `DRAFT_LANGUAGES` already carries MK / SQ / EN, and
   drafting writes each language out in full rather than translating, so each
   added language is real work and needs a native-speaker review.
4. **How is it charged?** Per seat, per draft, or a flat add-on. Model calls
   cost per draft, which is the argument for metering it rather than bundling
   it. Volume is low — a reporter writes a few pieces a day, not thousands.
5. **Which plan carries it?** `SubscriptionPlan` has FREE / BASIC / PRO /
   POLITICAL_DEFENSE. An add-on needs either a new plan or a per-client
   feature flag; a newsroom with several reporters wants per seat.

---

## 2. Службен весник (Official Gazette) Ingestion

**Status:** cleared to build, deliberately not started. The owner's call on
17 November 2026 was to hold and keep the details, so everything needed to
start on a later day is written down below rather than acted on. Nothing
blocks it: the content carries no copyright, the price is small, and the only
care needed is taking targeted extractions rather than a bulk mirror.

### Why it is on the list

The gazette is authoritative and dated. It turns *"an outlet claims X"* into
*"X was published in the gazette of 14 November"*, which is exactly what the
verification desk exists to establish, and exactly what a journalist needs
before writing.

### What was checked on 16 November 2026

Checked directly against the live site, not assumed.

**Access**
- There is no RSS feed and no public API.
- `robots.txt` disallows only `/bin/`, `/datasource/`, `/index/`, `/logs/`,
  `/temp/`, `/Transformations/`, `/MasterPages/` and `/UserControls/`. The
  public pages and the issue PDFs are not disallowed.
- The free-access archive is an Angular front end over two POST endpoints,
  `FreeIssue/GetIssueYears` and `FreeIssue/GetIssuesByYear`. Neither sits
  under a disallowed path.

**The 2026 question — confirmed, not inferred**

`GetIssueYears` returns 82 years: **1944 through 2025 and no 2026**. The free
archive stops at the end of the previous calendar year. The current year's
issues are only in the paid internet edition, whose own description says it is
*"за тековната година"* — for the current year.

That means the free tier's lag is not fixed. It is roughly one month in late
December and roughly twelve months in early January. For a product whose point
is knowing what was published recently, the free tier alone does not work.

**What the free data actually contains**
- Per issue: issue number, month name, title, and a PDF at
  `Issues/<32-hex-guid>.pdf`. 270 issues in 2025.
- `IssueDate` comes back as `/Date(-62135596800000)/` — year 0001, i.e. the
  field is empty. **There is no publication date in the free listing.** You
  get the month, not the day. The real date would have to be parsed out of
  each PDF.

### What the gazette actually contains

The chronological register's own description says it covers the titles of all
**законски, подзаконски и други акти** — laws, sub-legal acts and other acts —
published in the gazette. In practice a national gazette of this kind carries:

- **Laws** as adopted, and every amendment to them.
- **Sub-legal acts**: government decisions, ministerial rulebooks
  (правилници), ordinances, decrees, tariffs.
- **Appointments and dismissals** — ministers, directors of agencies and
  public enterprises, boards, judges, ambassadors. Dated, by name.
- **Decisions on state property, concessions and licences.**
- **Ratified international agreements.**
- **Election and referendum acts**, and acts of the Constitutional Court.
- **Municipal acts** where a municipality is required to publish centrally.
- An **announcements section** — company and status changes, bankruptcies,
  court and public notices, and declarations of void documents. The gazette
  sells a service for publishing a void-document notice, which confirms this
  section exists.

For NewsIntel the valuable parts are the dated appointments, the licences and
concessions, and the announcements section. An appointment with a date and a
name is a fact a story can be checked against; a concession award is the kind
of thing a reporter chases. The laws themselves matter less, because the
legal corpus already has its own reviewed pipeline.

**Confirm the exact breakdown before building** by opening one chronological
register — they are free, cover 1991 onward, and list every act title for a
year. Note they are scanned PDFs, so reading them needs OCR, not text
extraction.

### Two things found on the site

**The registers stop where the issues do.** The chronological registers run
1991–2025, the same embargo as the free issues. There is no 2026 register,
and they are scanned PDFs, so reading them needs OCR rather than extraction.

**The paid area authenticates with a client certificate, not a password.**
`members.slvesnik.com.mk` rejects an unauthenticated visitor with *"no user
certificate found"*, and offers a re-issue procedure for subscribers who
changed computer or reinstalled their operating system. Access is an X.509
client certificate.

This was first written up here as an obstacle to automated ingestion. It is
not one. A client certificate is a file: it can be installed wherever the
fetcher runs, and if the private key turns out to be non-exportable, the fetch
runs on the machine that holds it and syncs the results to the server. Either
way the data lands in our database. The only thing the certificate tells us is
that the subscription is sold to a person rather than to a system — a contract
question, not a technical one.

### What the law actually says

Checked against the Law on Copyright and Related Rights (Службен весник
бр. 115/2010), not assumed.

**Член 16 — Незаштитени творби.** Not copyright works:

- §2: *службените текстови од политичка, законодавна, административна и судска
  природа и нивните службени преводи* — official texts of a political,
  legislative, administrative and judicial nature, and their official
  translations.
- §3: *дневните и други вести ... едноставни факти и податоци* — news of the
  nature of ordinary media information, simple facts and data.

Everything the gazette publishes falls in §2, and every fact we would extract
from it falls in §3. **The content carries no copyright.** Summarising an
appointment or a concession award in our own words, with a citation to the
issue it appeared in, is not a copyright act at all.

**Член 120 — the database maker's right.** This is the one right that does
survive, and it exists independently of whether the contents are protected. It
covers the whole of a database, its substantial parts, and — §1(3) —
insubstantial parts *when used repeatedly and systematically* contrary to
normal use or unreasonably prejudicing the maker's interests.

**Член 121** balances it: a lawful user may use insubstantial parts for any
purpose and the maker may not prevent it, provided the use is not contrary to
normal use of the database. A paying subscriber is a lawful user.

So the line is not about whether we may use the acts. It is about whether we
mirror the publisher's database. Keep on the right side of it by:

- taking only what our clients' watchlists actually match, not a bulk copy;
- storing extracted facts and citations — act, date, issue number, names —
  rather than a corpus of their PDFs;
- publishing our own text, never theirs;
- fetching at a human pace rather than hammering the service.

Built that way the exposure is a subscription being cancelled, not a lawsuit,
and the questions below are worth asking but not worth waiting on.

### Pricing, from the publisher's own pages

All prices include 18% VAT. Approximate euro figures use the roughly pegged
rate of about 61.5 MKD to the euro.

**Internet edition — the current year's issues.** This is the one that closes
the 2026 gap.

| | MKD / year | approx. EUR |
|---|---|---|
| per user | 7,000 | ~115 |

**Regulations database — all legislation 1945 to today, consolidated.** A
different and larger product: not the issues as published, but the body of
regulation, searchable.

| Access | MKD / user | approx. EUR |
|---|---|---|
| 1 user, 12 months | 16,000 | ~260 |
| 2–5 users, 12 months | 14,000 | ~228 |
| 6–15 users, 12 months | 11,500 | ~187 |
| over 15 users, 12 months | 9,000 | ~146 |
| 1 user, 1 month | 2,000 | ~33 |

Contact for subscriptions: 02-55-12-425 / 02-55-12-427, +389-2-5512400.

### Free routes, checked on 17 November 2026

A journalist told the owner the latest Macedonian laws can be had without
paying, "just by asking ChatGPT". He is right that they can be had without
paying. The reason is not ChatGPT.

**What asking a chatbot actually is.** A model with web search reads whatever
secondary pages it can reach — news write-ups, a chamber of commerce PDF, a
law firm's summary — and without search it writes from training data. Neither
is the gazette. For most of what a journalist does that is fine: he wants to
know what the law says, he reads it, he checks it himself before filing.

It is not fine as a data source for this product, for a reason that is
specific rather than squeamish. The whole value of the gazette here is the
citation — *"published in Службен весник бр. 99 of 11 May 2026"*. A model
asked for that citation will produce one whether or not it has seen it, and a
fabricated issue number is the worst failure this product can have: confidently
wrong, in exactly the format that looks authoritative, inside the feature whose
job is to tell a reporter what is confirmed. The verification desk exists to
refuse that kind of claim. It cannot be built on one. There is also no feed —
nothing to ask "what changed today", which is the actual job.

**Where the journalist's free access really comes from.** On 16 April 2025 the
Association of Journalists of Macedonia (ЗНМ) and ЈП Службен весник signed a
memorandum: ЗНМ members get free access to all relevant laws, sub-legal acts
and legal documents through the gazette's mobile application. That is almost
certainly what he is using, whether or not he knows it is the mechanism.

This does not transfer to us, and the reason is not legal hair-splitting. It
is a benefit the journalists' own professional association negotiated for its
members, granted per person through an app. Feeding it into a commercial
product with its own paying clients is the thing that gets the memorandum
withdrawn for everybody. It is a worse version of the per-user subscription
problem, not a way around it — but it is a strong argument for the opposite
move: a newsroom client who is already a ЗНМ member has lawful access of his
own, and the clean arrangement is the one where he brings it.

**The paywall may not survive the year.** This is the finding that actually
changes the plan.

- On 23 December 2025 a draft amendment to the law on publishing regulations
  was posted on the ЕНЕР consultation platform. As drafted it only makes the
  electronic edition mandatory and the print edition optional.
- In September 2026 the Center for Change Management (ЦУП) published an
  analysis arguing free access is a constitutional right, and asked for the
  amendment to go further and state that access to laws, other general
  regulations and public notices *cannot be charged for*. They also set out a
  second route: striking Член 14 став 1 алинеја 1 at the Constitutional Court.
- Their financial case: the enterprise's revenue grew 10% over 2022–2025
  while its costs grew 22%, so subscription income is not what keeps it alive.
- A public debate, *"Is the rule of law possible with a commercial official
  gazette?"*, was held on 10 February 2026.

Not adopted as of today, and campaigns like this fail often. But it means the
7,000 MKD line is a question of timing rather than a permanent cost, and it is
an argument for buying the 2,000 MKD single month to learn the format rather
than committing to a year.

**Two free official sources that are not the gazette.**

*ЕНЕР* (`ener.gov.mk`) — the national register of draft regulations. Free, no
login, no `robots.txt` at all. It carries proposed regulations, consultation
deadlines, public comments and regulatory impact assessments. No RSS and no
documented API, but the same ASP.NET-with-a-JSON-backend shape as the gazette
site, so the endpoints are findable.

This does a different job and arguably a better one. The gazette tells you
what became law. ЕНЕР tells you what is *about to*, with the window in which
it can still be argued about — which is when the lobbying happens and when a
story is worth writing. It is free, and it is the right first build.

*The Assembly's open data portal* (`opendata.sobranie.mk`) — a CKAN instance
with a working API. `GET /api/3/action/package_list` returns 30 datasets;
`package_show?id=<name>` gives each one's resources.

| dataset | what it holds | format | last updated |
|---|---|---|---|
| `pratenici-2024-2028` | the current MPs | JSON | 17 Nov 2026 |
| `pratenicki-prasanja-2024-2028` | parliamentary questions | JSON | 17 Nov 2026 |
| `plenarni_sednici_2024-2028` | plenary sittings | — | — |
| `komisiski_sednici_2024-2028` | committee sittings | — | — |
| `n36ophn-pe3yjitatn` | parliamentary election results, 1990 to date | XLSX | Apr 2025 |

Both JSON sets were updated the day they were checked, which makes this a live
official feed rather than an archive. MPs are an entity registry we currently
maintain by hand; parliamentary questions are a story source with a date and a
named asker attached.

### Is it worth it

Yes, but not first, and not for a year up front.

7,000 MKD is small against what same-day official records do for the
verification desk, and the content carries no copyright. What the free-routes
check above changes is the order. ЕНЕР and the Assembly's open data portal are
free, open, already live and carry things the gazette does not — what is about
to become law, and who asked what in parliament this week. They cost nothing
to try and nobody's permission.

And the paywall itself is under active legislative challenge, so paying for
twelve months now may be buying something that becomes free partway through.

So: build the free sources first. Buy the single month at 2,000 MKD to learn
the issue format while that is happening. Commit to the year only once the
free work shows what the gazette adds on top of it. Take targeted extractions
rather than a bulk mirror, generate our own text, and ask the publisher about
a proper arrangement in parallel.

Checking the Assembly on 17 November 2026 sharpened this further — see entry
4. Parliament publishes its whole legislative pipeline free, current and as
Word files rather than scans, so what remains gazette-only is narrower than it
looked: executive acts that never reach parliament (government decisions,
ministerial rulebooks, concession awards, licences), appointments made by
government, and the announcements section. That is still worth paying for. It
is no longer the thing to build first.

One route that is closed: a journalist client's own ЗНМ access. It is lawfully
his and he may use it; it is not ours to build a pipeline on.

### What is left to ask, without blocking on it

The subscription is sold **по корисник — per user**, and the terms-of-use page
is a disclaimer about accuracy rather than a licence grant. Using a personal
subscription to feed a service that has its own paying clients is a question
about their contract, not about copyright, and the worst realistic outcome is
that they decline to renew.

Worth asking them, worth not waiting for:

1. Is there a redistribution or API arrangement, and what does it cost? If one
   exists it is cleaner and probably cheap.
2. Can a certificate be issued for a server rather than a person's machine?
3. Is the private key on the issued certificate exportable? If not, the
   fetcher runs on the machine that holds it.

The Macedonian counsel the project already needs for its legal references can
confirm the Член 120 reading when they review that material. Nothing above
depends on their answer to start.

### The exact endpoints, so this does not have to be found again

Recorded from the live site on 16 November 2026. Base host
`www.slvesnik.com.mk`. Both free endpoints are `POST`, both take and return
JSON, and neither sits under a `robots.txt` disallow.

**Which years are free**

```
POST /FreeIssue/GetIssueYears
Content-Type: application/json
body: {}
```

Returns a flat list of year numbers. On the day it was checked: 82 entries,
1944 through 2025. The absence of the current year is the whole reason the
paid tier matters — re-run this one call each January to see whether the
embargo has moved.

**The issues in one year**

```
POST /FreeIssue/GetIssuesByYear
Content-Type: application/json
body: {"year": 2025}
```

Returns one object per issue. The fields that matter:

| field | what it holds | usable? |
|---|---|---|
| `IssueNumber` | the gazette's own issue number | yes |
| `FileName` | a bare 32-hex GUID | yes — see below |
| `Title` | issue title | yes |
| `Month` | month name, Macedonian | yes |
| `IssueDate` | `/Date(-62135596800000)/` | **no — year 0001, the field is empty** |

`FileName` is not a path. The PDF lives at `Issues/<FileName>.pdf` relative to
the site root. 270 issues came back for 2025.

**The chronological registers**

```
GET /content/pdf/Hronoloski_Registar_<YYYY>.pdf
```

Free, no authentication, 1991 through 2025. Every act title published that
year. Scanned images rather than text, so OCR, not extraction.

**The paid area**

`members.slvesnik.com.mk` — an unauthenticated request lands on `NoCert.aspx`,
which is the X.509 client-certificate challenge described above.

Two things to re-check before writing a fetcher, because both are the kind of
thing that changes quietly: that the two POST endpoints still take the same
bodies, and that `robots.txt` still disallows only the eight administrative
paths listed earlier.

### How to build it

- `source_type: "government"` already exists in the country config schema, so
  the gazette fits the existing source model.
- Fetch the year listing, take the issues, extract text, and match against
  each client's watchlist — names, companies, municipalities. Match first,
  keep what matched; do not accumulate the rest.
- Store the extracted fact with its citation: act, date, issue number, names.
  Not a library of their PDFs.
- Dates must come from inside the PDF; the listing does not carry them, and
  the free registers are scanned, so those need OCR.
- Generate our own summaries. The facts are free to use; their text is their
  product and we have no reason to want it.
- Credentials and the certificate for the paid tier are the owner's to enter.

---

## 3. Municipality To Political Party Map

**Status:** parked, needs the source decided

### Why it is on the list

Knowing which party governs each municipality lets the product say *"this
story comes from an opposition-held municipality"*, segment coverage by who
governs the place being reported on, and give a journalist context that no
single article carries.

### Two different things, which should not be mixed

The original idea mentioned questionnaires. There are two separate sources
here and they have different reliability:

1. **Who holds each municipality** — public record from the State Election
   Commission after local elections. Hard fact, dated, cheap to obtain.
2. **How a municipality leans** — polling and survey data. Softer, needs its
   own sourcing, methodology note and date, and goes stale.

The first is worth doing on its own. The second should only be added if we can
cite the pollster and the fieldwork dates, in line with the rule that the
product does not assert what it cannot support.

### Where it would live

There is no municipality data in the codebase today. `municipality` appears
only as a keyword in a topic classifier.

The storage path is cheap and needs no migration:

- `Entity` already has a `metadata_json` column.
- The entity registry is YAML-driven (`config/countries/north_macedonia.yaml`)
  with `scripts/validate_entity_registry.py` to check it.
- `political_leaning` already exists as a concept on `sources`, with the
  vocabulary unknown / left / center / right / government / opposition.

So a municipality's governing party can be registry data with a validator,
rather than a schema change.

### Open questions

1. Which election cycle, and what happens when it changes? Local elections
   move these; the map needs an effective date, not a current value.
2. Mayor's party, council majority, or both? They differ, often.
3. Do we add polling at all, or only hard election results?
4. Where do the official results come from in machine-readable form?
   Partly answered on 17 November 2026: the Assembly's open data portal
   (`opendata.sobranie.mk`, a CKAN instance with a working API) publishes
   `n36ophn-pe3yjitatn` — parliamentary election results from 1990 to date, as
   XLSX. That is the national picture, not the municipal one, so the State
   Election Commission is still the source for who governs each municipality.
   The same portal carries the current MPs and their parliamentary questions
   as JSON, both updated daily, which is a better answer to a different
   question we had not asked: where an entity registry of sitting politicians
   should come from instead of being maintained by hand.

---

## 4. Собрание (Assembly) Ingestion

**Status:** BUILT on 18 November 2026. `src/ingestion/assembly_fetcher.py`,
`scripts/ingest_assembly.py`, and an `assembly:` block in
`config/countries/north_macedonia.yaml`. Free, current, machine-readable, no
account, no certificate, no fee.

Three things the live site taught us that no amount of reading would have,
all of them silent failures rather than errors — they are written up under
"What the build found" below and each is pinned by a test.

### Why it is here

The owner's journalist contact, asked where he gets the law from, said he
takes it from the Assembly's own site and gets a great deal of his data there.
He is right, and checking it moved the gazette from first place to second.

### What the materials register holds

`sobranie.mk/materijali-parlament.nspx` is a search over everything put before
parliament. For the 2024–2028 composition alone it returned **1,448 items**,
the newest dated four days before it was checked.

Filters, which are the useful part:

- **Status** — delivered to MPs, first / second / third reading, in committee,
  closed, rejected.
- **Type** — about 35 of them. The ones that matter here: draft law,
  consolidated text of a law, authentic interpretation of a law, budget,
  ratification of international agreements, elections/appointments/dismissals
  of public offices, confidence in the government, resignation of the
  government, dismissal of a minister, citizens' initiative, amendments,
  constitutional amendment stages.
- **Procedure** — regular, shortened, urgent. A concessions law moving under
  shortened procedure is a story on its own.
- **Initiator** — an MP, the Government, or a group of voters.
- **EU alignment** — aligned or not aligned.
- **Composition** — back to 2008.

Each row carries title, type, archive number (`08-6945/1`), date received, the
named proposers, status and the responsible committee.

### Each item has a stable page and its full text

`sobranie.mk/detali-na-materijal.nspx?param=<guid>` — one GUID per material,
so it is a citable permalink.

A detail page adds the authorised proposer separately from the full proposer
list, the ministry where there is one, both committees, and a Документи
section. Worked example, archive number 08-6945/1, 13 November 2026:

> Предлог на закон за дополнување на Законот за концесии и јавно приватно
> партнерство, по скратена постапка — second reading, proposed by MPs,
> authorised proposer Тони Јаревски, with Калтрина Беќири and Лидија Петкоска.

The documents are **`.docx` and `.doc`**, served from `sp.sobranie.mk` through
`/preview?id=<guid>&url=<sharepoint url>&method=GetDocumentContent`. Word
files are text. **No OCR**, unlike the gazette's scanned chronological
registers — this is the single biggest practical advantage over the paid
route.

The site's own search posts to one generic endpoint,
`POST /Routing/MakePostRequest`, rather than a documented API.

### The open data portal, again

`opendata.sobranie.mk` is CKAN with a working API and 30 datasets. The current
MPs and their parliamentary questions are JSON and were both updated on the
day they were checked. Parliamentary election results run back to 1990 as
XLSX. See the gazette entry for the table.

### What the Assembly does not give us

This is the honest limit, and it is the reason the gazette entry stays open
rather than being closed as solved.

- **The published act.** Parliament gives the bill and its passage. The
  gazette gives the authoritative published text with its issue number and
  official date. For a verification desk those are different citations, though
  "adopted on this date, archive number 08-6945/1, proposed by these named
  MPs" is itself dated, official and citable — and for a political story it is
  often the better fact.
- **Everything the executive does alone.** Government decisions, ministerial
  rulebooks, ordinances, tariffs, concession *awards*, licences. None of these
  pass through parliament. Gazette only.
- **Most appointments.** Parliament elects and dismisses the offices that are
  its own to fill. Ministerial and agency appointments made by government are
  not here.
- **The announcements section.** Company and status changes, bankruptcies,
  court notices. Gazette only.

So the division is clean: the Assembly covers the legislative pipeline, free
and in full; the gazette covers executive acts and announcements, which
parliament never sees.

### What the robots files say, read properly

**`sobranie.mk`** serves a Cloudflare-managed robots.txt. For `User-agent: *`
it is `Allow: /` with `Content-Signal: search=yes, ai-train=no, use=reference`,
and it states that any restriction is an express reservation of rights under
Article 4 of EU Directive 2019/790. A long list of named training crawlers —
GPTBot, CCBot, ClaudeBot, Google-Extended and others — is disallowed outright.

Read straight: general fetching is allowed, training on it is refused, and the
sanctioned use is *reference*. That is what we want anyway — cite it, link it,
summarise it in our own words with attribution, never train on it. Note that
`ai-input` is not specified, which under the signal's own rules means the
operator neither grants nor restricts it. Worth knowing that this is a
platform default rather than something the Assembly wrote.

**`opendata.sobranie.mk`** is CKAN's stock file: `Disallow: /api/` with
`Crawl-Delay: 10`. A portal published for reuse whose robots file waves
crawlers off its API is a contradiction in the default, not a policy. Resolve
it by downloading the dataset resource files, which are not disallowed, rather
than polling `/api/`, and by honouring the ten seconds.

**No licence is declared on the datasets** — `license_id` comes back empty.
For a state open data portal that is an oversight rather than a refusal, and
the Член 16 analysis in the gazette entry applies to the contents either way.
Still worth one email to `sobranie@sobranie.mk` to have it in writing.

### How to build it

1. Poll the materials register for new items, filtered to the current
   composition. Match against each client's watchlist before keeping anything
   — names of proposers, subject matter, named institutions.
2. Store the citation as the unit: title, type, archive number, date received,
   named proposers, status, committee, and the detail-page GUID as the
   permalink.
3. Pull the `.docx` only for items that matched, and extract text from it.
   Keep extracted facts, not a copy of their document library.
4. Take MPs and parliamentary questions from the CKAN resource files; they are
   JSON and current, and MPs should feed the entity registry that is kept by
   hand today.
5. Identify the fetcher honestly, run it at a human pace, never train on any
   of it, and always publish our own words with a link back.
6. Treat shortened and urgent procedure as a signal in its own right, and the
   EU-alignment flag as another.

### What the build found

Three things that would each have produced a working-looking ingester
returning wrong data.

**The register misreads dotted dates.** Its own interface shows dd.MM.yyyy,
so that is what anyone would send. Asking for materials since `01.11.2026`
returned 485 items — it had read 11 January. Asking since `12.11.2026`
returned none, because it read December, which has not happened. Neither
call failed. ISO `yyyy-MM-dd` is parsed correctly, so the fetcher sends only
ISO and raises on anything else rather than quietly fetching the wrong year.

**The document host does not exist publicly.** The API hands back URLs on
`sp.sobranie.mk`, which is NXDOMAIN — an internal SharePoint host. Documents
have to go through the site's own proxy at
`/preview?id=…&url=…&method=GetDocumentContent`.

**That proxy converts everything to PDF.** Parliament stores `.doc` and
`.docx`; what arrives is always PDF, with a real text layer because the files
were born as Word. So the extension in the API says nothing about what you
get, and an earlier draft that refused to read anything ending `.doc` would
have skipped real full texts. Extraction uses `pypdf`, which the project
already had for the legal corpus — no new dependency.

Also worth knowing: the two calls disagree with each other on casing. The
list sends `MethodName`, the detail sends `methodName`. Normalising them is
the obvious tidy-up and it breaks the call, so a test pins both.

### What it does

- Takes the register entry for every material, because it is small and it is
  the citation worth keeping: title, type, archive number, date, named
  proposers, status, procedure, committees, EU-alignment flag.
- Downloads a material's own document only when the material matched a
  client watchlist, matching across Cyrillic and Latin so a client tracking
  "Jarevski" matches parliament's "Јаревски".
- Stores the document text *under* the citation, never instead of it.
- Keys on the material GUID through `platform`/`external_id`, so a second run
  recognises what it already holds rather than re-ingesting on an edit.
- Identifies itself honestly, waits 1.5s between requests by default, and
  never trains on any of it — which is what `ai-train=no, use=reference`
  asks and what we wanted anyway.

Dry run by default:

```
python scripts/ingest_assembly.py --since 2026-11-01 --max-items 50
python scripts/ingest_assembly.py --apply
```

### The open data portal, built 18 November 2026

`src/ingestion/assembly_open_data.py`, plus `--questions` on the ingest script
and `scripts/propose_mp_registry.py`.

**915 parliamentary questions**, each with the MP who asked, the minister or
institution it was put to, the status, and a sitting date for 626 of them.
Ingested whole and deduplicated on the question id, because the dataset is
published as a file rather than by date — there is no incremental endpoint.

**120 sitting MPs** with party and constituency, offered as proposed entity
registry entries. 112 of them are not in the registry today.

#### The field that holds no answers

The questions dataset has a `ShortAnswer` column. It contains no answers. Of
the 796 questions marked answered, **784 hold a copy of the question text**
and the other 12 hold the string "Одговор на пратеничко прашање", which is a
document title. Not one is a reply.

Storing it would have had this product attribute an MP's own question to the
minister as that minister's answer — a fabricated quote, in the feature whose
whole job is attribution. The field is never read. What we record instead is
the status, which is reliable, plus a line saying the answer's text is not
published in this dataset.

#### Two silent failures the live run exposed

Both looked like success.

**An id in a URL fragment deduplicates to nothing.** `normalize_url` strips
fragments before the duplicate check, so every question collapsed onto one
URL. A first run of 915 reported "1 new, 914 already held". The id lives in a
query parameter now.

**The fuzzy title check discarded real records.** Parliament puts the same
question to three different ministers — three distinct acts with three
distinct ids. The pipeline's same-source fuzzy title heuristic treated two of
them as repeats, and since it compares against a window of recent articles,
*which* two changed between runs: run one stored 459, run two stored 161
more, and it never settled. Fixed in `src/processing/pipeline.py`: a record
carrying its source's own id has exact identity, so the heuristic is skipped
for it. Feeds without ids — RSS, scraped pages — still get it, which is what
it was written for. Both halves are pinned by tests.

The question title was part of that: it used to be "Пратеничко прашање од
{MP} до {addressee}", identical for every question one MP put to one
minister. It is the question text now, which is also what a reader wants.

#### On personal data

The MP dataset also carries each member's date of birth and personal email.
Neither bears on what a politician does in office, so neither is read. Name,
party and constituency are the public facts about a public role.

### Still to do

- ~~Decide whether to apply the MP registry proposal.~~ Applied on 18
  November 2026: 80 entities became 192, 291 aliases became 731, and the
  curated 455 lines are byte-identical. Four MPs are held without a bare
  surname because they share one with somebody already in the registry. The
  generated Latin aliases still cannot know that a name is also spelled
  another way in the press, so press variants remain a hand-curation job.
- ~~Check that 112 generated people are safe to match on.~~ Audited on 18
  November 2026 against 52,264 articles of Macedonian law, and they were not.
  See "What the audit found" below.
- **The Latin aliases are Macedonian transliterations, and 21 MPs have a
  letter Albanian spells differently.** Беким Ќоку is written "Bekim Qoku" in
  Albanian-language press and the registry offers "Bekim Kjoku"; Џафери is
  "Xhaferi", not "Dzaferi"; Беќири is "Beqiri", not "Bekjiri". Nothing
  mismatches because of this -- the forms simply never appear, so those MPs
  are matched only on their Cyrillic names, and Albanian-language coverage of
  Albanian MPs is the half of the market it costs. A letter map alone cannot
  fix it: the right transliteration depends on whose name it is, not on which
  character it contains. This needs a native speaker going down the list once.
- Ask `sobranie@sobranie.mk` to put the open data licence in writing. The
  datasets declare none.
- A scheduled run. Both are manual scripts on purpose: they should be watched
  for a few weeks before they run unattended.


---

### What the audit found: a surname is not a name

Every alias in the registry was run over the 52,264-article legal corpus --
the only large Macedonian text the project holds. Laws barely name anyone: a
few cadastral landowners, the odd official. Even so, **56 confident wrong
attributions** came out of it, across 20 of the generated surnames:

| alias | matched | belongs to |
|---|---|---|
| Села | 10 | the plural of "село", village. Not a person at all. |
| Cеков | 4 | Киро Цеков, Иљо Цеков -- not the MP Миле Цеков |
| Андонов | 4 | Ѓорѓе Андонов -- not Мито Андонов |
| Попов | 3 | Атанас Попов -- not Сергеј Попов |
| Иванов | 3 | Сотир Иванов -- not Душко Иванов |
| ...15 more | 32 | each one a different real person |

18 of the 108 generated surnames collided with a namesake, and the matches
were indistinguishable from real ones downstream: confidence 1.0, provenance
`curated_lexicon`, publishable. The registry's own validator had passed the
file, correctly -- it checks that an alias points at one entity *in the
registry*, and the registry holds 192 names while the country holds everyone
else.

The fix was not to drop the surnames. The press writes "Николовски" after
writing "Љупчо Николовски" once, and losing the second mention loses most
political coverage. It was to make the surname conditional: a new alias
option, `requires_any_in_document`, lets an alias fire only inside a piece
that also carries the person's full name. That is the rule a newsroom already
follows, so it costs almost no recall, and it reads the whole article rather
than the sentence, because the second mention is by definition in a different
sentence from the first.

After it: **2 wrong attributions, both from hand-curated entries**, none from
anything generated. One surname, "Села", is refused outright in both
alphabets -- a guard cannot help a word that means "villages", because an
article about Зиадин Села may well also be about villages.

### The four shared surnames, guarded the same day

The bare surnames predating the generator were pinned in
`tests/test_registry_surname_guards.py` as a ratchet, and four of them were
taken off it the same afternoon. "Димовски" was the one alias still producing
false matches in the corpus; "Милевски", "Спасовски" and "Џафери" were each
shared with a sitting MP who had been denied the same alias for exactly that
reason, which made the asymmetry hard to defend.

Requiring the full name is only half a guard for a surname two MPs share. It
settles "Талат Џафери ... Џафери рече", and it settles "Муса Џафери ...
Џафери рече", because Муса's own full name matches and Талат's guard does
not. What it leaves is a piece naming both in full, where a bare "Џафери"
means neither man and whoever holds the alias takes it -- a confident
attribution decided by nothing but alphabetical order.

So aliases gained the other half, `excludes_any_in_document`: the surname is
Талат's until the namesake is in the room, and then it is nobody's. Over the
legal corpus afterwards, **the registry produces no wrong attributions at
all** -- 56 before the guards, 2 after the first pass, 0 now.

Two things this did not do:

- **The namesakes did not get their surnames back.** Емил Спасовски could in
  principle hold "Спасовски" guarded by his own name and excluding Оливер's,
  exactly mirrored. The validator rejects two entities owning one alias key,
  and relaxing it would mean deciding which guard wins when both pass --
  which today is alphabetical order, the thing the exclusion exists to
  prevent. Оливер keeps the surname because he is the one people mean.
- **A namesake outside the registry still cannot be excluded.** "Димовски"
  relies on the full-name requirement alone, because Димо Димовски is a name
  in a cadastral record, not an entity. The requirement is enough there; the
  exclusion is only needed when both people are prominent enough to appear in
  one article.

While writing the ratchet test, the test itself was found to have a hole: it
decided whether an alias was part of a name by comparing the alias's words
against the name's, and a hand-written Latin form need not match the
mechanical transliteration. "Xhaferi" is how Albanian press writes Џафери and
transliterates to "Dzaferi", so it was never examined at all -- nor were
"Mexhiti", "Filipce", "Sekerinska" and "Mickovski". Counting words rather
than comparing them closed it.


### Institutions and places, audited 18 November 2026

Organizations and locations were put through the same corpus test as the
surnames. Locations came back clean. Four organization aliases did not:
"Владата" was taking 146 foreign governments out of bilateral treaties,
"Алтернатива" and "Вреди" were ordinary words, and "МНР" is also the
agricultural term for a maximum residue level.

The person rule did not transfer. Requiring the full name nearby works for a
surname because that is how the second mention got there; the press never
writes "Влада на Република Северна Македонија" at all, so the same guard
would have deleted the government from its own coverage. An institution is
ambiguous about *which country's* it is, and the text says so immediately
after the name -- so that is what gets read.

Still open, and deliberately not guessed at:

- ~~**Левица, Беса, ДОМ, ГРОМ, ЗНАМ** are party names that are also ordinary
  words.~~ Settled on 18 November 2026 without a news corpus, because what
  separates the readings is a fact about the two languages rather than a
  frequency. Each of the five needed a different answer: see "Five parties
  named after ordinary words" below.
- **Bosnia and Herzegovina is not in the registry**, so "Владата на Босна и
  Херцеговина" now matches nothing rather than matching ours. Silence is the
  right failure, but the country is worth adding.
- **"Алтернатива" at the start of a sentence** is still ambiguous: the party
  and the noun are both capitalised there. Case sensitivity removed the six
  measured hits, all mid-sentence.

### Five parties named after ordinary words

Левица is "the left", Беса is the Albanian word of honour, ДОМ is "home",
ГРОМ is "thunder", ЗНАМ is "I know". None matched anything in the legal
corpus, because laws do not discuss parties, so there was no measurement to
work from -- only the languages, and they gave different answers for
different names.

**Capitals settle running prose.** The ordinary word is lower case there, so
"Левица" is the party and "европската левица" is the political left. That is
the whole fix for Левица, and the residual is a sentence that happens to
start with the word.

**Capitals settle nothing in an all-capitals headline**, where every word
looks like an acronym -- and Macedonian headlines are often set that way. So
ДОМ, ГРОМ and ЗНАМ additionally require the piece to be about party
politics. A story about a care home called ДОМ does not mention a coalition
or an election; a story about the party does.

**Capitals settle nothing at all for a name a person can have.** Besa is a
common Albanian given name, so "Беса" and "Besa" carry both guards.

The vocabulary behind `requires_party_context` deliberately leaves out
"влада", "министер", "собрание" and "политик". A story about a care home can
carry all four -- the minister visited, the Assembly passed the law -- and a
term that does not separate the two readings only makes the guard look
stronger than it is. The stems are also cut short of the noun: Macedonian
builds adjectives off them, and "коалициј" does not appear in "коалициониот
договор", which is the sentence most likely to name the party.

It is a requirement rather than an exclusion on purpose. A requirement that
misses turns into a mention not found. An exclusion that misses turns into a
care home attributed to a political party at confidence 1.0.

Still open: a politician actually named Besa would defeat both guards, and
"Алтернатива" or "Левица" opening a sentence is still ambiguous. Both want a
news corpus, which is the thing this project does not yet hold.

## 5. Facebook: Posts, Comments And Replies

Researched 18 November 2026. Not started. The short version: **comments on
your client's own Page are fully available and worth building; comments on
somebody else's portal are not what they look like.**

### What is already here

`src/ingestion/facebook_fetcher.py`, 218 lines, is wired into `scripts/ingest.py`
and has an admin screen (`frontend/src/adminFacebook.tsx`) and a table
(`facebook_page_monitors`). It reads **Page posts only** — no comments
anywhere in it — one page of results with no pagination and no `since`, so a
run re-reads the same recent posts rather than catching up. It has no tests.
`FACEBOOK_ACCESS_TOKEN` is blank and is listed in `docs/OWNER_ACTIONS.md`, so
nothing has ever run against the live API.

There is also **no comment storage**. A comment is not a `RawArticle` — it
has a parent, an author who is a member of the public, and no URL of its own
— so this needs its own model whatever route is taken.

### Route 1 — Pages the client owns or manages. Recommended.

The client authorises the app once through Facebook Login. That grants
`pages_show_list`, `pages_read_engagement` and `pages_read_user_content`,
which return posts, comments, **comment IDs**, and therefore replies, since a
reply is fetched from `/{comment-id}/comments`.

This is the honest fit for what this product does. The question it answers —
*who is attacking my client, and what did they say* — is mostly asked of the
client's own page, and the client can grant that access because it is theirs
to grant. No scraping, no grey area, and the client can revoke it.

Cost: a Meta app, Business Verification (a registered legal entity and
documents, so an owner action), and App Review for Advanced Access if the app
is to work for more than its own test users.

### Route 2 — Other people's public Pages. Crippled, and worth knowing why.

Reading a portal's Page that you do not manage needs **Page Public Content
Access**, which goes through App Review plus Business Verification. Approval
is discretionary and the stated purpose has to be analysing or displaying
public posts and engagement.

The part that matters and is easy to miss: **apps using PPCA do not receive
the `id` field on comments.** Meta applied that to all API versions on
7 September 2021, and getting comment IDs requires the MODERATE task on the
Page being queried — which means being its admin, which is Route 1.

Without comment IDs:

- **no replies.** A reply thread is read from the comment's own ID. There is
  no ID, so there is no thread.
- **no stable deduplication.** Every run re-reads the same comments as new
  text with nothing to match them on. This project has already been bitten by
  exactly that with parliamentary questions, where a missing stable id made
  runs store 459 records, then 161 more, and never settle.
- **no link to a comment.** Nothing to cite, and citing the source is this
  product's whole posture.

So Route 2 yields portal posts, plus comment text with no structure. Posts
are genuinely useful; the comments are much less than they sound.

### Route 3 — Meta Content Library. Does not apply.

Research access, reviewed by an independent body, for academic and non-profit
researchers. The published eligibility excludes commercial enterprises. This
is a commercial product, so it does not qualify, and applying as something it
is not would be the wrong kind of shortcut.

### Route 4 — DSA Article 40. Does not apply, twice over.

Vetted researcher access under Delegated Regulation (EU) 2025/2050, in force
29 October 2025. Applications go to a national Digital Services Coordinator
and must show **independence from commercial interests**. Same disqualifier
as Route 3, and North Macedonia is not an EU member state, so there is no
coordinator to apply to. Worth tracking only if a university partner ever
wants to do the research half of this.

### Route 5 — Scraping, or a third-party scraping API. No.

It breaks Meta's terms whoever runs it, including when a paid service runs it
on your behalf. It also contradicts the product: a monitoring tool whose
output is meant to be citable, and which may end up as evidence in a
defamation matter, cannot have collection that opposing counsel can
characterise as unauthorised access. The robots.txt reasoning already written
down for the gazette applies here with more force, not less.

### Asked again on 18 November 2026: is there a way round the paperwork

Short answer: not through Facebook. But the thing actually wanted — knowing
what the public is saying about a client — has a route with no gatekeeping
at all, and it is not built yet.

**Scraping with a logged-in account.** No. Not mainly for the legal reason:
accounts used this way get banned, so the collection stops working at the
worst time, and a monitoring product whose evidence trail vanishes when an
account dies is not a product. The legal reason stands behind it.

**Scraping logged out** is a better question than it looks. In
*Meta v. Bright Data* (N.D. Cal., January 2024) Judge Chen held that Meta's
terms do not reach logged-off scraping of public data, because the terms
bind people who are logged in, and struck down the clause that tried to
extend the ban past logout. Meta dropped the rest of the case the following
month. But: it is one district court on a contract question, not appellate
precedent and not a CFAA ruling; Meta can rewrite the terms; and in practice
Facebook throws a login wall at logged-out sessions, so the yield is partial
and unstable.

The part that settles it for this project is its own rule. Facebook's
robots.txt opens:

> Collection of data on Facebook through automated means is prohibited
> unless you have express written permission from Facebook

This project already decided, while researching the gazette, that a
robots.txt reservation is respected rather than argued with. That rule was
not adopted because it is legally compulsory everywhere; it was adopted
because this product cites its sources and may end up supporting a
defamation claim. Scraping Facebook would mean keeping the rule where it
costs nothing and dropping it where it costs something.

**Buying the data from someone else.** Two different things sold under one
name. Resellers who scrape and sell have the same problem one step removed —
the data still came from automated collection Meta prohibits, and the
invoice does not change that. Licensed enterprise listening platforms are
real, Brandwatch being the one clearly described as licensed, but it is
enterprise pricing, and no vendor in this search would confirm in writing
that its Facebook coverage includes comments from Macedonian pages. That is
the question to put to any of them before a demo: *do you return comment
text, comment authors and replies for a Macedonian public Page, and under
what licence.*

**A caveat that may weaken even the client-owned route.** One vendor guide
reports that without the Business Asset User Profile Access feature — itself
App Review plus Business Verification — the author fields on comments come
back empty for people who are not admins of the Page. If that is right, a
Page owner's own comments arrive as text with no commenter attached, which
is most of the value gone for an attack-attribution product. Verify this
against Meta's own docs before counting on Route 1.

### Measured on 19 November 2026: what a logged-out page actually hands over

Checked rather than argued about. A public Page was opened with no account,
on BBC News because it is unambiguously public and busy enough to be a fair
test.

What came back: the post text, the link preview, the timestamp, and the
engagement line -- **301 reactions, 51 comments, 8 shares**. Then exactly
**one** comment, with its author, its age and its like count, followed by
"View more comments" and "View all 4 replies".

Clicking "View more comments" did nothing. No expansion, no second comment,
and no login prompt either -- the control is simply inert without a session.
The replies behaved the same way.

So reading ten public Pages for posts and comments does not fail first on
policy. It fails on delivery. **Facebook counts the comments at you and
withholds them**: 51 exist, 1 arrives. Getting the other 50 needs a
logged-in session, which is the clearest terms breach of the lot, is what
gets accounts banned, and is the one thing that will not be written here.

For posts alone a logged-out page does carry real content -- but the
official API returns the same posts without any of this, and the ten Pages
can be configured in `config/countries/north_macedonia.yaml` today.

### The portals' own sites are open, and mostly have no comments

Checked the same day. `telma.com.mk` disallows only `/wp-admin/`,
`kanal5.com.mk` disallows nothing, `sitel.com.mk` ships a stock Drupal
policy, and `time.mk` disallows a few paths. `kajgana.com` publishes
Content-Signals -- the same mechanism this project already read and
respected while researching the gazette.

The catch is that the broadcasters' own sites carry no comment section worth
reading. That is precisely why the argument happens on Facebook, and why
those comments have no cheap substitute. Forum-style sites like Kajgana are
the exception, and they are open.

### The route with nothing to apply for: YouTube

Not in the repo. `src/ingestion/` has RSS, the generic scraper, the Assembly
fetchers and the Facebook post fetcher, and nothing else.

YouTube's Data API returns comments **and their replies** on any public video
through `commentThreads.list`, with **an API key and nothing else** — no
OAuth, no app review, no business verification, no legal entity, no privacy
policy, no annual checkup. One quota unit per call, 100 comments per page,
10,000 units a day free.

Macedonian broadcast is concentrated in a handful of outlets — Sitel, Kanal 5,
Telma, Alsat-M, TV21 — and they run YouTube channels. TV21's is the only one
this search put a number on, around 64K subscribers on a third-party tracker.
That is the thing to check first: pull the comment counts on a week of
uploads from the main outlets and see whether the volume justifies the build.
It is an afternoon's work and needs nobody's permission.

Also unbuilt and worth a look for the same reason: Telegram channels, and
whatever comment systems the portals run on their own sites, where the
project's existing RSS and scraper work already applies and robots.txt can be
honoured properly.

### If it gets built

1. A comment model with the platform's own id as the identity key, the same
   `platform` + `external_id` contract the Assembly ingester uses.
2. Route 1 only, behind a per-client authorisation the client can revoke.
3. Comments feed the existing attack path (`client_incidents`,
   `attack_reviews`), which is where they are actually wanted.
4. Fix the existing post fetcher while in there: pagination and a `since`
   window, and tests, which it has none of.

Owner actions either way: a Meta developer app, Business Verification with a
registered entity, and the access token. None of these are the assistant's to
do.

## Not In This File

Work already identified and owner-gated lives in `docs/OWNER_ACTIONS.md`:
hosting and domains, production secrets, a real `AI_API_KEY`, Macedonian
counsel for legal references, labelling campaigns, and native-speaker review
of the Macedonian and Albanian strings.
