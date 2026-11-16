# NewsIntel Idea Backlog

Three ideas raised on 16 November 2026, parked until there are enough details
to build them. Nothing here is started. Each entry records what is already in
the codebase, what was actually checked rather than assumed, and the specific
questions that have to be answered before work begins.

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

**Status:** parked, feasibility checked, pricing known, licensing unresolved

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

### Two obstacles found on the site

**The registers stop where the issues do.** The chronological registers run
1991–2025, the same embargo as the free issues. There is no 2026 register.

**The paid area needs a client certificate, not a password.**
`members.slvesnik.com.mk` rejects an unauthenticated visitor with *"no user
certificate found"* and offers a re-issue procedure for subscribers who
changed computer or reinstalled their operating system. Access is an X.509
client certificate tied to a user and a machine.

That matters more than the price. A server-side ingester would need that
certificate installed on the server, and the whole re-issue flow assumes one
human on one machine. It is a strong signal that automated access is outside
the intended use of the subscription, which makes the licensing conversation
unavoidable rather than optional.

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

### Is it worth it

On cost alone, yes — 7,000 MKD a year is small against what the data does for
the verification desk, and the one-month database option at 2,000 MKD makes a
cheap trial possible before committing.

The real gate is not price.

### The unresolved question: licensing

The subscription is sold **по корисник — per user**. NewsIntel would not be
one user reading the gazette; it would be re-serving gazette content to its
own paying clients. The terms-of-use page is a disclaimer about accuracy and
authenticity, not a licence grant, and the footer reserves all rights.

In most jurisdictions the *text* of a law is not copyrightable, but the
publisher's compilation, PDFs and database are their product. Which of those
NewsIntel would be redistributing depends on how the feature is built —
quoting a dated reference is a different act from serving the PDF.

The per-machine client certificate described above is the practical form of
the same problem: the access model is built for one human at one computer, so
a server reading the gazette on a schedule is not what the subscription
anticipates, whatever the licence turns out to say.

**This is a question for the Macedonian lawyer the project already needs for
its legal content, and for the publisher directly.** Do not build against a
guess. A redistribution or API arrangement may simply be available for a
negotiated price, and asking costs a phone call.

### If it goes ahead

- `source_type: "government"` already exists in the country config schema, so
  the gazette fits the existing source model.
- Scrape the year listing, fetch each new issue PDF, extract text, and match
  against each client's watchlist — names, companies, municipalities.
- Dates must come from inside the PDF; the listing does not carry them.
- Credentials for any paid tier are the owner's to enter.

### Open questions

1. Does the publisher permit redistribution to our clients, and at what price?
   Ask them directly before building.
2. Which product do we actually need — the current-year issues (7,000), the
   regulations database (16,000), or both?
3. Do we serve the gazette text, or only dated references and links back?
   The second is much safer and may be enough.
4. Can a subscription certificate be issued for a server rather than a
   person's machine? If not, paid ingestion does not work as designed, no
   matter what it costs.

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

---

## Not In This File

Work already identified and owner-gated lives in `docs/OWNER_ACTIONS.md`:
hosting and domains, production secrets, a real `AI_API_KEY`, Macedonian
counsel for legal references, labelling campaigns, and native-speaker review
of the Macedonian and Albanian strings.
