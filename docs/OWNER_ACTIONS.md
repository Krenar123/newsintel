# NewsIntel Owner Actions

The codebase can prepare and validate the platform, but it cannot create your
commercial accounts, approve legal advice, or choose your public identity. Do
these steps in order. Keep ingestion stopped until the production database is
ready.

## 1. Choose Hosting And Domains

Buy or prepare one cloud/VPS account and one domain. Create two DNS names:

- `app.yourdomain.com` for the dashboard
- `api.yourdomain.com` for the FastAPI service

Prefer a managed PostgreSQL database. Record the database host, database name,
username, password, and whether the provider requires SSL.

## 2. Create Production Secrets

Copy `.env.production.example` to a private `.env.production` file on the
server. Replace every `yourdomain.com` and `replace-with-...` value. Do not send
the completed file in chat and do not commit it to source control.

Keep these settings until each integration is tested:

```text
AI_GROUNDING_REQUIRED=true
ENABLE_AI_INTELLIGENCE=false
ENABLE_AI_SUMMARIES=false
SMTP_ENABLED=false
FACEBOOK_ACCESS_TOKEN=
```

## 3. Choose And Configure AI

Create an Anthropic API account and key if you want the currently implemented
provider. Put the key only in the production secret store:

```text
AI_PROVIDER=anthropic
AI_API_KEY=your-private-key
AI_MODEL=claude-haiku-5-5
AI_RESPONSE_MODEL=claude-opus-5-5
ENABLE_AI_INTELLIGENCE=true
AI_GROUNDING_REQUIRED=true
```

Two models are configured on purpose. `AI_MODEL` summarizes every ingested
article, so it is the cost driver and stays on the cheapest current model.
`AI_RESPONSE_MODEL` writes the response drafts, press briefings, and chat
answers a client actually reads, so it runs on the strongest one. Lower
`AI_RESPONSE_MODEL` to `claude-sonnet-5-5` if you want to cut that cost; keep
both on current model ids rather than dated snapshots.

Then run:

```powershell
python scripts/verify_ai_grounding.py --require-provider
```

Do not enable AI for clients if that check rejects the provider response.

## 4. Appoint Macedonian Counsel

Choose a qualified lawyer in North Macedonia. Give them the packet under
`reports/legal-review`. In Admin, assign each legal reference with the lawyer's
real jurisdiction and qualification reference. Only the lawyer should approve
effective dates, corrections, and final legal status.

The response assistant is communications support, not a substitute for legal
advice.

## 5. Facebook Access

There are two separate things here and they cost wildly different amounts.
Do the first one. It takes an evening and needs no company, no website, no
review and no waiting.

Nothing on Facebook has ever been fetched: the token has never existed, the
three Pages in the country file are disabled placeholders, and the one row
in `facebook_page_monitors` points at `facebook.com/demo-public-page`, which
is not a real page. So the first run of this is also the first test of it.

### Tier 1 — a Page somebody will cooperate on. One evening, no paperwork.

This works because an app in **Development mode** can read data for anyone
holding a role on it, and Development mode skips App Review entirely. It
gives the full picture for that Page: posts, comments, **comment authors**
and **reply threads**.

It does **not** give you the ten portals. Nothing in Tier 1 does.

1. **Pick the Page.** Any Page you administer. Your own, a client's, or one
   you create in two minutes purely to test the pipeline end to end. If it
   is not yours, its admin has to be willing to click one thing in step 4.
2. **Make a Meta developer account** at `developers.facebook.com` with a
   normal Facebook account. Free, a few minutes.
3. **Create an app.** Choose the Business type. **Leave it in Development
   mode** — switching to Live is what triggers everything in Tier 2.
4. **If the Page is not yours**, invite its admin under App Roles → Testers.
   They accept the invitation from their own notifications. They can remove
   themselves later and that revokes it.
5. **Generate a user token** in the Graph API Explorer: select the app,
   "Get User Access Token", tick `pages_show_list`, `pages_read_engagement`
   and `pages_read_user_content`. This token lasts an hour or two.
6. **Turn it into a Page token that does not expire.** Exchange the
   short-lived user token for a long-lived one (about 60 days), then call
   `/me/accounts` with that to get the Page token, which carries no expiry.
   Check it in Meta's Access Token Debugger — it should say "Never". It can
   still be invalidated if the admin who granted it loses access to the Page.
7. **Put it in `.env` yourself** as `FACEBOOK_ACCESS_TOKEN`. There is no
   `.env` file in this checkout yet; copy `.env.example`. Do not paste the
   token into a chat, a commit, or a screenshot.
8. **Say which Page**, by handle. That is the last thing needed from you.

What happens after that is not yours: the Page gets configured, comment
storage gets built (a comment is not an article and has no model yet), the
post fetcher gets the pagination, `since` window and tests it currently
lacks, and the whole thing gets run against the real API for the first time.

### Tier 2 — the ten portals. Weeks, and worth less than it sounds.

Reading Pages nobody will cooperate on needs **Page Public Content Access**,
and that is the chain that starts further back than it looks. Each step is
blocked by the one above it:

1. **A registered legal entity.** Business Verification does not take
   personal documents — incorporation or business-registration papers, a
   government tax document, and a utility bill or bank statement whose
   address matches official records exactly.
2. **The website first.** Verification checks a site that loads over HTTPS
   and confirms ownership by domain or phone, so Owner Action 1 blocks this.
3. **A privacy policy and a working data-deletion callback** on that domain.
4. **Business Verification.** Up to about 14 business days.
5. **App Review**, per permission, with a screencast of the permission being
   used in the product, and the app switched to Live mode first — which
   itself needs verification done.
6. **Data Use Checkup** every year afterwards.

And then: apps using Page Public Content Access **do not receive comment
ids**, so no reply threads and no stable way to avoid storing the same
comment twice. Tier 2 buys the portals' *posts*, properly and reliably. Its
comments are a much worse deal than Tier 1's.

Worth verifying before committing to any of this: one vendor guide reports
that comment author fields come back empty without a further feature,
Business Asset User Profile Access, which is its own App Review. If true it
affects Tier 1 as well, and it is the single fact most worth checking
against Meta's own documentation first.

Sources, because much of the procedural detail above comes from third-party
guides that disagreed with each other:
Meta's [access levels](https://developers.facebook.com/docs/graph-api/overview/access-levels),
[permissions reference](https://developers.facebook.com/docs/permissions),
[Page Public Content Access](https://developers.secure.facebook.com/documentation/development/features-reference/page-public-content-access),
the [Live mode](https://developers.facebook.com/blog/post/2019/09/23/live-mode-for-production-use/)
post, and a [token exchange walkthrough](https://embedsocial.com/blog/facebook-graph-api/).

## 6. Confirm Entity Extraction Has Its Models

The Docker image installs both spaCy models. Any other way of running the
API -- a virtualenv on a server, a rebuilt developer venv -- needs them
installed explicitly:

```powershell
python -m spacy download en_core_web_sm
python -m spacy download xx_ent_wiki_sm
```

Without them nothing breaks loudly. Extraction falls back to the curated
registry, so coverage of anyone outside the 192 curated names stops, no
attacker is ever proposed for an attack, and the review queue never fills.
`GET /health/ready` reports this under `entity_extraction`; it deliberately
does not fail readiness, because restarting a container does not install a
model.

### How good the models are, measured

With both models installed, extraction finds **44% of the named
entities in an article and is wrong about half of what it reports**
(precision 52%). The curated registry on its own is right 82% of the
time and finds 18%. Organisations -- parties, ministries, institutions
-- have 21% recall, and Albanian-language articles score less than half
what Macedonian ones do on precision. Measured on 90 articles from 26
sources, the fifteen partisan portals included. The gold set is
`evals/entity_extraction/gold.jsonl`; run it with:

```powershell
python scripts/evaluate_entity_annotations.py evals/entity_extraction/gold.jsonl --split holdout --extractor local
```

### Asking a model instead (optional, costs money)

A model can be added to the ensemble. It is off by default:

```text
ENABLE_LLM_NER=true
LLM_NER_MODEL=claude-haiku-5-5
```

It needs `AI_API_KEY` from §3. Every name it returns must appear in the
article or it is discarded, and every name it finds goes to the review
queue exactly as a spaCy discovery does -- turning this on widens what
a reviewer sees, never what a client sees.

**Measured, 9 December 2026.** It beats both other arms on the holdout
split, and it is the first thing in this product to raise recall
without costing precision:

| arm | holdout P / R | calibration P / R |
| --- | --- | --- |
| registry only | 81.1 / 20.8 | 82.4 / 19.3 |
| registry + spaCy | 54.9 / 43.1 | 53.0 / 44.0 |
| registry + spaCy + Haiku | 65.3 / 75.7 | 62.3 / 71.7 |
| **registry + Haiku, spaCy off** | **86.1 / 77.1** | **88.3 / 75.8** |

**Turn spaCy off when you turn the model on** (`ENABLE_SPACY_NER=false`).
Keeping both costs ~23 points of precision *and* loses recall: when the
two disagree on a type, `_resolve_type_conflicts` can let the spaCy
guess win, and every disagreement in the holdout was spaCy calling a
person or an organisation a location -- Муса ал-Кони, Натали Вуд, 4TV,
Лукоил, and the EU. Each costs twice, as a wrong type and a missing
right one. Running with both on logs `spacy_and_model_both_on`.

21 articles, 14 sources, 21 calls, **0 failed and 0 candidates
refused** -- across the whole split the model did not once return a
name the article does not contain, so the span guard dropped nothing.
Cost **$0.0106**, which the harness reports as **$0.51 per 1,000
articles**: about **$1.50 a month** at the observed 95-150 articles a
day.

Read the gain for what it is. Recall rises 43.1% -> 75.7% in what a
*reviewer* sees. Publishable precision and recall do not move at all
(81.1% / 20.8%), because a model discovery is never publishable -- so
the key raises what can be found, and the review queue decides what
is published. Discovery was the binding constraint; review throughput
is the next one.

Every response is recorded in `evals/entity_extraction/responses` and
committed, so the run above is reproducible for nothing:

```powershell
python scripts/evaluate_entity_annotations.py evals/entity_extraction/gold.jsonl --split holdout --extractor llm --cache evals/entity_extraction/responses --offline
```

Re-record (and pay again) only after changing the prompt, the schema,
or the model.

## 6b. Publish The First Weekly Brief

The free public brief is written by the scheduler on Sunday at 19:00
UTC. To publish one now, as staff:

```powershell
curl -X POST "https://your-host/api/v1/admin/briefs/weekly" -H "Authorization: Bearer YOUR_TOKEN"
```

Then read it with no token at all, which is the point:

```powershell
curl "https://your-host/api/v1/briefs/weekly"
```

It only names entities somebody has approved. On a fresh registry that
means it will name almost nobody — working the entity review queue is
what makes the brief read like a newsletter rather than a list of
headlines. Nothing emails it yet; see `docs/PRODUCT_DIRECTION.md` §5.

## 6c. Import Who Held Which Office

Offices come from Wikidata, which is CC0 and carries ministers, mayors
and party leaders with start and end dates. One SPARQL query per run:

```bash
python scripts/import_wikidata_roles.py --dry-run
```

```bash
python scripts/import_wikidata_roles.py --apply
```

Three things to expect.

**It may refuse.** The query service was in an active outage on 28
November 2026, rate-limiting to one request a minute. A run that
cannot fetch writes nothing and says so — a half-imported office table
has gaps that look like facts. Wait a minute and run it again.

**Most statements have no dates.** Wikidata records that somebody held
an office far more often than when. Undated rows are stored and will
never answer a question about a year; the script prints how many.

**New names land in the review queue.** A person the registry does not
hold is created as `needs_review`, not approved, with their
wikidata.org link attached. Approving them is the fastest work in that
queue — a name, an office and a citation — and until somebody does,
those names stay out of client-facing answers. Pass
`--no-create-entities` to attach offices only to names you already
hold.

## 6d. Work The Entity Review Queue

This is the product's operator bottleneck, and three features wait on
it: the weekly brief will not name an unreviewed person, precedent
search will not take one as a subject, and the Wikidata office import
files new names into it. Clearing it is what turns those on.

Admin → Data quality → Entity Review. It opens on the names **more
than one outlet carries**, which on a real corpus was 33 of 562 — the
rest were seen once, in one outlet, and are rarely decidable and
rarely matter. Each row shows the outlets, how many articles, and one
sentence the name appears in, which is usually enough to decide in a
second. Tick several and use **Approve selected** or **Hide
selected**; renaming and retyping stay per-name, because a bulk
control that offered them would be a way to mislabel fifty names at
once.

Start at the top tier and work down. The second tier — seen more than
once in a single outlet — is where a portal's page furniture collects:
on the test corpus six names from one outlet's sports widget accounted
for 237 mentions.

## 6e. Second Factor And The Access Record

This product holds, for a political figure, a list of everybody
attacking them and drafts of what they intend to say. A password was
the only thing in front of it.

**It is on by default** for staff and for clients on the Defence and
Campaign plans. Those accounts sign in as usual and are taken to an
enrolment screen before anything else: a QR code to scan, a box for
the six digits, and a "type the key instead" link for a phone that
will not scan. Confirming it unlocks the same session, so nobody
signs in twice. From then on, signing in asks for a code as well as
a password, and the box for it appears only once the server says it
is needed.

Until 30 November 2026 there was no such screen. Those accounts
signed in, were refused every page, and the instruction here was to
run this by hand:

```bash
curl -X POST "https://your-host/api/v1/auth/2fa/setup" -H "Authorization: Bearer YOUR_TOKEN"
```

That still works, and it is still how you would enrol from a
terminal. It is no longer what a client's press officer has to do on
their first morning.

**The secret is shown once and never again** -- losing it means an
administrator clears `users.totp_secret` by hand. Turning it off
needs a current code, not just a session, so a stolen session cannot
disable it.

Who must carry one is configurable:

```text
REQUIRE_SECOND_FACTOR_FOR_STAFF=true
REQUIRE_SECOND_FACTOR_FOR_PLANS=political_defense,campaign
PRIVILEGED_TOKEN_EXPIRY_HOURS=2
```

Those accounts also get **two-hour sessions** instead of twelve. A
stolen token is worth what is left of its life.

### Who read what

Every read of a client's data writes a row to `client_data_access`,
including refused attempts by other accounts, and the client can read
their own record at `GET /api/v1/clients/{id}/access-log`. It records
which page was opened, never what was searched for -- the operational
request log is deliberately the other way round, and
`src/api/access_log.py` says why.

Nothing updates or deletes those rows. If the ЗЗЛП retention question
in section 4 produces a deletion requirement, it will need a
deliberate route; there is not one today.

## 6f. Have The Macedonian And Albanian Reviewed

**One evening each, from somebody who speaks the language. Nothing is
blocked on it; the interface works in all three today.**

There are two sets of words now, and both want the same evening.

The **interface**: `frontend/src/i18n.ts`, 51 phrases in English,
Macedonian and Albanian, picked in the sidebar.

The **brief itself**: `src/phrasebook.py`, 100 sentences in the same
three. This is what the client actually reads -- the headline, the
summary, the advice on each row, the next step, and the whole reader's
digest. It was added on 29 November 2026, when a Macedonian account's
dashboard was found to be opening "брифот е готов: Христијан
Мицкоски: medium coverage to check before writing".

Both sets are Claude's. They are complete and well-formed --
`pytest tests/test_translations.py tests/test_phrasebook.py` checks
that every key exists in every language, that no placeholder was
dropped in translation, that no language is still English, and that
the Macedonian is in Cyrillic -- but no test can tell you whether a
Macedonian political consultant would write the sentence that way,
and a clumsy sentence in somebody's own language reads worse than
English does.

What to hand a reviewer:

1. Open the dashboard, switch the sidebar picker to Македонски, and read
   the top line and the four question buttons. That is almost everything
   a client sees.
2. Then open a client account and read its brief in Македонски: the
   first line, the paragraph under it, and the numbered next steps.
   Those are the sentences in `src/phrasebook.py`, and they are the
   ones a paying client reads every morning.
3. The full lists are `frontend/src/i18n.ts` (the `mk` and `sq` blocks,
   side by side with `en` above them) and `src/phrasebook.py`, where
   each entry is `_add(key, english, macedonian, albanian)` in that
   order. A phrase like `"{count} спомнување"` has `{count}` replaced
   by a number; leave the braces alone.
4. Changing a phrase is changing one line. Re-run
   `pytest tests/test_translations.py tests/test_phrasebook.py`
   afterwards.

Worth knowing while reviewing: the advice sentences are written out
once per severity rather than slotting a word like "medium" into a
template, because the adjective has to agree with its noun. If
`среден` and `средна` look inconsistent across two lines, check the
noun before reporting it.

Four things are deliberately **not** translated, so do not report them
as bugs:

* the client's own watchlist labels and entity names -- they are data,
  and "Ана Петровска" is her name in any language;
* a quoted allegation inside the summary. It is a sentence lifted
  verbatim from an outlet, and translating it would be putting words
  in their mouth;
* the chat answers, which the server writes in English. Making the
  server answer in the reader's language is a prompt and a model
  rather than a dictionary; it is open work in
  `docs/PRODUCT_DIRECTION.md` §D;
* the operator screens in Admin, because staff work in English.

## 6g. Turn On The Newsletter

**An evening, plus a day or two of waiting for DNS. Nothing else is
blocked on it — the brief is published and readable whether or not
anybody is emailed.**

The brief is written every Sunday at 19:00 and, once this is on, sent
at 19:30. It is off by default and **refuses to send half-configured**
rather than going out from an address nobody can reply to. Four
settings:

```bash
BRIEF_EMAIL_ENABLED=true
BRIEF_EMAIL_FROM=brief@your-domain.mk
BRIEF_EMAIL_SENDER_IDENTITY="Your company DOOEL, street and number, Skopje"
PUBLIC_BASE_URL=https://your-domain.mk
```

`BRIEF_EMAIL_SENDER_IDENTITY` is a legal name and a postal address,
not "NewsIntel". A commercial message has to identify its sender, and
it goes in the footer of every message. The send stops with
`no_sender_identity` while it is empty.

`PUBLIC_BASE_URL` is where the confirm and unsubscribe links point.
They are in somebody else's inbox, so localhost produces a dead link
for every reader.

SMTP itself reuses the settings in section 2 (`SMTP_HOST`,
`SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`). **Set the password in the
environment yourself; never put it in a commit.**

### Before the first send

1. **SPF, DKIM and DMARC on the sending domain.** Without them a
   political newsletter from a new domain goes to spam, and this is
   not something the code can do for you — it is three DNS records at
   whoever hosts your domain, and your SMTP provider gives you the
   values. Allow a day for them to propagate.
2. **Send yourself one first.** Subscribe your own address through the
   form, confirm it, then:

```bash
curl -X POST "$API/api/v1/admin/briefs/weekly/send?country_code=mk&dry_run=true" -H "Authorization: Bearer $TOKEN"
```

   `dry_run` is **true by default** and composes every message in full
   without sending any, so what it reports is what would go out. Pass
   `dry_run=false` when you are satisfied.

3. **Check the list before a real send:**

```bash
curl "$API/api/v1/admin/briefs/weekly/subscribers?country_code=mk" -H "Authorization: Bearer $TOKEN"
```

   It returns counts, never addresses. That is deliberate: nobody
   needs a route that prints a political newsletter's subscriber list,
   and a route that exists is a route that leaks.

### What the law needs from you, and what the code already does

The code records consent the way the ЗЗЛП wants it recorded: nothing
is sent to an address until somebody clicks a link in it, and the row
keeps the exact words they agreed to, when they agreed, and from
where. Unsubscribing is one click, needs no account, and works from
the mail client's own button.

Three things are still yours, and two of them are questions for the
counsel in section 4:

- **How long an unsubscribed row may be kept.** The code keeps it
  deliberately — a deleted row cannot stop the next sign-up being
  mailed on the strength of the consent just withdrawn — but "keep
  forever" is not an answer a regulator accepts. Ask what period
  applies.
- **A deletion route** for somebody who asks to be erased entirely
  rather than just unsubscribed. There is not one today. Same
  question, same section.
- **A privacy notice** the sign-up form can link to. The consent text
  is in `src/delivery/brief_email.py` (`CONSENT_TEXT`), in all three
  languages; counsel should read it before the first real send.

### What is not built

A bounced address is counted and logged, not acted on: acting on it
needs an inbound mail route this product does not have. If a provider
starts rejecting, you will see it in `send_failures` on the row and in
the `brief_email_failed` log lines. There is no open or click
tracking, and none is planned — it would mean a tracking pixel and a
redirect domain, and nothing here needs either.

## 6h. Invite The First Client

Onboarding is an invitation, not a public sign-up form: you open the
door, and the person who holds the link does the rest themselves.
Admin -> Platform -> **Invitations**:

1. Their email address, the organisation name they will see on the
   sign-up screen, and the plan you sold them. Leave the plan as
   "let the account type decide" and they start on the conservative
   default for whatever they say they are -- free for a reader,
   Monitor for everyone else.
2. **Send the link yourself.** It is shown once. Only its hash is
   stored, so it cannot be read back out of this screen later; a lost
   link is re-issued, not recovered. It is good for a fortnight and
   works once.
3. They pick what kind of account it is, set their own password --
   nobody here can read it -- search the registry for names to watch,
   and land on a dashboard the corpus has already filled. Their first
   brief covers the last fortnight rather than the last day, because
   on the first morning "nothing changed since yesterday" is true and
   useless.

Two things still land on your desk afterwards:

* **Identity verification**, if the account will draft statements in
  its own name. Admin -> Platform -> "Who may speak as themselves".
  Watching, searching and briefs need none of it.
* **Names they asked for**, in Admin -> Platform -> "Names clients
  asked for". Approving one points the request at a registry row; it
  does not create one. Find or create the entity first (section 6d),
  then paste its id. Their watchlist matches the text meanwhile, so
  nobody is waiting on you to see coverage.

## 6i. Record What A Transfer Bought

**A minute per payment, in Admin -> Platform -> "What this client has
bought".** This is the billing system: there is no card checkout, by
decision (section 2 of `docs/PRODUCT_DIRECTION.md`), and the first
clients pay by bank transfer against an invoice.

1. Pick the client. You see all fourteen allowances, whether each one
   comes from their plan or from something they bought, and how much
   is left.
2. Click one of the five the price list sells -- an extra watched
   entity, fifty chat questions, a response draft, a press brief, a
   Facebook Page -- or choose any feature from the full list.
3. **Read the line above the button before pressing it.** It says
   what the number is now and what it will become. A grant *replaces*
   the plan's allowance rather than adding to it, so granting one
   watched entity to a client whose plan includes ten leaves them
   with one. The line turns into a warning when that happens.
4. Put the invoice number in the note. It is kept with your email
   address and the date, and that list is the record of what was
   sold.

There is no delete. Rows are additive and never edited: a wrong grant
is corrected by granting again, and both rows stay. If you want to
end something, grant it with quantity `0`; to give unlimited, use
`-1`.

A client who runs out is told so in the product, with the date their
allowance comes back. You do not need to do anything for that.

## 7. Apply Database Migrations

Run this once per deployment, before starting the API, and never from two
places at the same time:

```powershell
python -m alembic upgrade head
```

A database created by `scripts/setup_db.py` is already stamped. A database
that predates Alembic is at the baseline schema, so stamp it once with
`python -m alembic stamp head` and upgrade from there.

## 8. Run The Release Gate

For local code checks:

```powershell
.\venv\Scripts\python.exe scripts\release_gate.py
```

For a running production rehearsal, store the password in the current terminal
and run the live checks:

```powershell
$env:NEWSINTEL_ADMIN_EMAIL="admin@yourdomain.com"
$env:NEWSINTEL_ADMIN_PASSWORD="your-private-admin-password"
.\venv\Scripts\python.exe scripts\release_gate.py `
  --base-url https://api.yourdomain.com `
  --check-active-env `
  --require-ai
```

After the release gate passes, test a backup and restore, create the first real
client and watchlist, and only then start the 15-minute scheduler. Social-media
ingestion remains parked until news quality is dependable.
