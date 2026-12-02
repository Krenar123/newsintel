# Roadmap to launch — 1 December 2026

Written by crossing the 166 route declarations in `src/api/` against what
`frontend/src` actually calls, the build order in `PRODUCT_DIRECTION.md`
against what is marked DONE, and the databases in `data/` against what
they contain. Everything below is counted, not estimated from memory.

"A session" means one unit of work of the size this project has been
delivering: measure, build, guard with mutation-verified tests, document,
merge. Two to four hours of machine time.

---

## Two gates, not one

**Pilot-ready** — one client you know personally, on a server, watched by
you daily. Needs Phase 1 and Phase 3.

**Sale-ready** — a client who pays €399 a month and whom nobody is
watching hour by hour. Needs Phase 2 and Phase 4 as well.

Most of what is left is the distance between those two, not between here
and the first.

---

## Where it stands today

| | |
|---|---|
| API routes | 166 declared, 25 with no caller in the frontend |
| Tests | 2,014 passing, 9 skipped (all PostgreSQL parity) |
| Migrations | 10, head `c7f2a914be05`, schema repaired 29 Nov |
| News articles in `data/newsintel.db` | **0** |
| The corpus every measurement used | `data/news-corpus-2026-11-26.db`, 1,578 articles |
| Pushed to `github.com/Krenar123/newsintel` | current |

The product has never ingested a live article on this machine. Every
number quoted for extraction, attacks and chat answers comes from the
November snapshot.

---

## Phase 1 — development that needs nothing from you

Ordered by what a client notices first.

**1. ~~The live ingestion cycle, end to end.~~ DONE 1 December 2026.**
43 of 44 sources answered, zero errors, 306 articles in six and a half
minutes. The fetching needed nothing. Two defects downstream of it were
found and fixed: `ingest.py --process` read one batch of 100 and printed
"Done" (the cause of the six per cent corpus), and three copies of the
source-health rule had drifted, one of which reported a broken scraper
as `rss_only`. See `PRODUCT_DIRECTION.md` §K.

**Disk, measured:** 41 KB an article, a median 59 articles a day per
source, so roughly **2,500 a day, 100 MB a day, 36 GB a year**. Size the
server's disk from that, and treat it as a floor.

**2. ~~Notifications end in the database.~~ DONE 1 December 2026.**
The client's Alerts page now shows what the rules found, each rule
shows its own history, and a finding can be marked read. Probing the
routes first found that a client could *see* a finding and got 403 on
both opening its history and clearing it. See `PRODUCT_DIRECTION.md` §L.

**Playwright installed 1 December 2026** (539 MB, not the 170 MB
estimated). The suite ran for the first time and found that a client
could not click their widest coverage window — the refresh button sat
on top of it. 40 passed, 8 skipped. See `PRODUCT_DIRECTION.md` §M.

**3. ~~The client's own access record.~~ DONE 1 December 2026.** Its
own page at the foot of the client's navigation. Measured first: all
676 recorded reads on the demo were the client's own, so the page
asks for `scope=others` and reports the rest as one line. A NULL
comparison in the new filter was dropping refused attempts — the one
row the record exists for. See `PRODUCT_DIRECTION.md` §O.

**4. ~~Chat history.~~ DONE 1 December 2026.** A reload comes back to
the conversation, with its sources, and a follow-up continues the
same thread instead of starting a new one. Earlier threads are
listed under the composer. See `PRODUCT_DIRECTION.md` §P.

**5. ~~A client changing their own watchlist.~~ DONE 1 December 2026.**
Its own page beside the dashboard: search, watch, stop watching, and
ask for a name the registry does not hold. The refusal at the plan
cap said "You are following 7 things you follow"; it is a sentence
now. See `PRODUCT_DIRECTION.md` §Q.

**6. ~~The newsletter's public end.~~ DONE 2 December 2026.** `/brief`
is public, readable with no account, with a real consent box and a
sentence for every way subscribing can be refused. Confirm and
unsubscribe already had pages. The brief's own prose reads in the
reader's language too, as of 2 December — and fixing it closed a
hole that was already shipping, where every subscriber got one
English sentence on any week the clusterer had not run. See
`PRODUCT_DIRECTION.md` §R and §S.

**7. Admin leftovers.** *Part done, 2 December 2026.* The newsletter
half has a panel — subscriber counts, compose, dry run, and a send
that is not rendered until a dry run has said how many it would be.
See `PRODUCT_DIRECTION.md` §T.

The maintenance half followed on 2 December: recanonicalise,
watchlist resolve and the daily send, all through one shared
look-before-you-change-it control, with the review queue's size
beside them.

**Phase 1 is done.** What is left of it is three routes nobody is
blocked on: one client's daily brief, the legal review queue, and
Facebook page edit/delete.

**8. ~~PostgreSQL parity.~~ DONE 1 December 2026.** PostgreSQL 16 was
already installed here; the nine tests were skipped for want of an
environment variable, not a server. They pass. Two of the three
dialect branches had never been covered, and one of them hid an
entity from production that development could find. See
`PRODUCT_DIRECTION.md` §N.

**9. The deployment runbook is written in PowerShell.** *Half a session.*
It was written for Windows; you are on macOS. Worth rewriting while
executing it against a local copy, so the document is one you have
actually followed rather than one you will debug at 2am.

**Phase 1 remaining: the newsletter's public pages and the admin
leftovers — the two pieces nobody is blocked on.** Everything §I
listed as built-and-unreachable now has a page.

---

## Phase 2 — needs a key, an account or a network call

Each of these is built or scripted and waiting. None is speculative work.

| What | What it needs from you | What it unlocks |
|---|---|---|
| Haiku extraction arm | `AI_API_KEY` | The measured upgrade on P51/R45 — the whole §3 case. Costs cents to evaluate. |
| §3b event memory | the same key | One Haiku call per cluster; two years of coverage becomes a few hundred lines |
| §3c precedent search | the key **and** PostgreSQL + pgvector | "Has this happened before" — the question the product is sold on |
| Offices over time (§3a) | permission to call Wikidata | `entity_roles` is **empty** and the chat's history mode asks `office_summary` about every named figure. Script exists: `scripts/import_wikidata_roles.py` |
| The newsletter | SMTP credentials | §5 delivery; `SMTP_ENABLED=false` until a test send |
| Facebook | a client's Page, or a vendor feed | The comment importer is not built; it is the same work either way and will be built for the first source that produces data |
| YouTube comments | a free API key | The one legitimate comment stream measured. Parked at your request |

---

## Phase 3 — deployment

**`docs/DEPLOY_VPS.md` is the runbook**, written 1 December 2026 and
POSIX throughout. The decision behind it: a €8/month Hetzner VPS
rather than Render or Fly, because the scheduler never sleeps and the
corpus grows 36 GB a year — both of which a platform prices badly.
The four-service compose file already exists; a platform would need a
second deployment description to maintain.

What was prepared on 1 December so these steps are short:

- `docker-compose.caddy.yml` — TLS with automatic certificates, no
  certbot cron to forget.
- `scripts/make_production_env.py` — generates the passwords, prints
  none of them.
- `.env.*` is gitignored at last. It was **not**, and the repository
  is public.
- The API and dashboard are off the public interface; only Caddy
  holds a port.
- `tests/test_deployment_config.py` guards all of that.

### What a first boot was measured doing, 2 December

Docker is not on this Mac, but the Python half of the stack can be
run against the PostgreSQL 16 that is. Booted exactly as the compose
file does, against an empty database, it produced:

| | |
|---|---|
| Tables | 42, stamped at head |
| Users | **0** |
| Sources | **0** |

So the deployment came up correct and unusable. Signing in as the
only account the runbook names returned `401 Invalid email or
password`; the scheduler would have read a list of zero sources
every fifteen minutes. `validate_env.py --strict --check-db` — the
runbook's own verification step — called it healthy. The seeding
existed in `scripts/setup_db.py --seed`; nothing ran it.

Fixed: a one-shot `bootstrap` container the API and scheduler cannot
start without, idempotent, which creates the schema, loads the 44
sources and creates the administrator. The same boot now ends `200`
and `Ready: 1 administrator(s), 44 active source(s).`

Two more traps went with it: `.env.production.example` put the
dashboard on host port 80, which Caddy needs, so the documented
deployment could not have got a certificate; and
`${SCHEDULER_NO_EMAIL:+--no-email}` expanded for any value, so
setting it to `false` switched email off exactly as firmly as `true`.

The steps that remain are the ones only the owner can take:

1. A server, and two DuckDNS names pointed at it.
2. Run the generator on the box, then bring the stack up. The
   bootstrap runs itself.
3. `validate_env --strict --check-db`, `backfill_search_text
   --force`, `smoke_test`.
4. Enrol an authenticator on the first sign-in — staff 2FA is on by
   default and there is one administrator.
5. A backup **and a restore actually performed**.

Still untested, and unavoidable: no container has ever been built.
Docker is not on this machine, so the first `up` is the first run of
the Dockerfiles, the Caddy overlay and the compose graph.

---

## Phase 4 — before anyone pays

- **Macedonian counsel** on the legal library. Not optional and not
  something this project can substitute for.
- **The Macedonian and Albanian read by a speaker.** `src/phrasebook.py`
  is ~100 phrases written without one.
- **The entity gold set reviewed by a Macedonian speaker.** 703 labels,
  all by Claude, never checked. Every extraction number rests on them.
- Privacy notice, terms, and the consent record for the newsletter.
- The price list fixed, and the first invoice recorded through the
  billing screen rather than a spreadsheet.

---

## Deliberately not being built

Self-serve card billing (Stripe does not sell to North Macedonia),
automated identity verification, Facebook comment collection outside
Tier 1, and the personal-account bot.

---

## If it were mine, in this order

~~Live cycle~~ → ~~notifications~~ → ~~PostgreSQL parity~~ → push and deploy a pilot →
Wikidata roles → the AI key and the Haiku arm → the rest of Phase 1
against a real client's complaints rather than against this list.

The reason to deploy before finishing Phase 1: items 3 to 7 are all
"somebody has to ask for it", and a real client asking is better evidence
than this document.
