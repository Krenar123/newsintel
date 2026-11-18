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

## 5. Facebook Access, If And When It Is Wanted

Nothing here is urgent and none of it is the assistant's to do. The reason it
is written down is that the order matters: each step is blocked by the one
above it, and the chain starts further back than it looks.

**You do not need permission from every client.** Permission is only needed
to read the comments under a client's *own* Page. Reading what the portals,
parties and politicians post publicly needs nothing from anybody except
Meta approving the app. See `docs/IDEA_BACKLOG.md` entry 5 for why the
comments under *other people's* posts are a poor deal either way — Meta
withholds the comment id there, which removes replies and any stable way to
avoid storing the same comment twice.

### What only you can do

1. **A registered legal entity.** Business Verification does not accept
   personal documents. It wants incorporation or business-registration
   papers, a government tax document, and a utility bill or bank statement
   matching the address, with the legal details matching official records
   exactly.
2. **The website first.** Verification checks a site that loads over HTTPS
   and confirms ownership by domain or phone, so Owner Action 1 (hosting and
   domains) has to be finished before this can start.
3. **A privacy policy and a working data-deletion callback**, on that domain.
   App Review checks both.
4. **Business Verification itself.** Up to about 14 business days.
5. **App Review**, per permission, with a screencast showing the permission
   actually being used in the product. The app has to be switched to Live
   mode first, and that switch needs verification already done.
6. **Data Use Checkup** every year afterwards, for as long as the access is
   held.

### What each client does

One click, once: the ordinary "connect your Facebook Page" authorisation that
every social media tool uses, granting `pages_show_list`,
`pages_read_engagement` and `pages_read_user_content`. They can revoke it
themselves at any time, and it only ever covers Pages they already
administer. A client who says no simply keeps the rest of the product.

### You can try it with one client before any of the above

An app in Development mode can read data for people who hold a role on it —
Administrator, Developer, Tester or Analytics User — and Development mode
skips App Review entirely. So one willing client whose Page admin accepts a
Tester invitation is enough to run the whole thing end to end and see
whether the comments are worth having, before spending a day on
verification paperwork.

Sources worth re-reading before acting, because much of the detail above
comes from third-party guides that disagreed with each other:
Meta's [access levels](https://developers.facebook.com/docs/graph-api/overview/access-levels),
[permissions reference](https://developers.facebook.com/docs/permissions),
and the [Live mode](https://developers.facebook.com/blog/post/2019/09/23/live-mode-for-production-use/)
post.

## 6. Apply Database Migrations

Run this once per deployment, before starting the API, and never from two
places at the same time:

```powershell
python -m alembic upgrade head
```

A database created by `scripts/setup_db.py` is already stamped. A database
that predates Alembic is at the baseline schema, so stamp it once with
`python -m alembic stamp head` and upgrade from there.

## 7. Run The Release Gate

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
