# Getting NewsIntel live, on one box

Written 1 December 2026, for a first pilot deployment. The older
`CLOUD_DEPLOYMENT_RUNBOOK.md` is the same shape in PowerShell; this
one is the sequence as actually executed, from a Mac to a Linux
server.

## Why a VPS and not a platform

Render, Fly and Railway are less work on day one and the wrong shape
for this application on day ninety.

- **The scheduler never sleeps.** It wakes every fifteen minutes and
  makes outbound requests to forty-three sites. On a platform that is
  a background worker billed around the clock, and it is the single
  most expensive line.
- **The corpus grows 36 GB a year** (measured, 1 December: 41 KB an
  article, about 2,500 articles a day). Managed Postgres is priced
  per gigabyte and that curve gets unpleasant; a VPS disk does not.
- **Scraping from platform IP ranges gets blocked** more often than
  from a plain datacentre address.
- The four-service compose file already exists and works. A platform
  means writing and maintaining a second deployment description.

The cost of a VPS is that you own the operating system. With Docker,
unattended upgrades and provider snapshots, that is about an hour a
quarter.

**Recommended: Hetzner CPX21** — 3 vCPU, 4 GB, 80 GB disk, about €8 a
month in their Nuremberg or Helsinki regions. The 80 GB is the number
that matters: two years of articles plus Postgres overhead. A CX22
(40 GB) also works and fills up in year two.

## 0. Push, which only you can do

There are no GitHub credentials on the development Mac, so this step
is the owner's. The remote is six weeks behind; the push is a clean
fast-forward of 279 commits.

```bash
git push origin main
```

If it asks for a password, GitHub no longer accepts one: make a
personal access token with `repo` scope and paste that instead, or
switch the remote to SSH.

**Before the first push, confirm for yourself that no secret is
going out.** This was checked on 1 December and the repository is
public:

```bash
git check-ignore -v .env.production
```

That must print a match. If it prints nothing, stop.

## 1. A hostname, free for now

Two names are needed, one for the dashboard and one for the API.
DuckDNS gives them away and works with Let's Encrypt:

1. Sign in at duckdns.org with GitHub.
2. Create `newsintel` and `newsintel-api`.
3. Point both at the server's IPv4 address once you have it.

Both names resolving to the same box is correct — Caddy routes by
name.

## 2. The server

```bash
ssh root@YOUR_SERVER_IP

apt update && apt upgrade -y
apt install -y docker.io docker-compose-plugin git
systemctl enable --now docker

adduser --disabled-password --gecos "" newsintel
usermod -aG docker newsintel
```

Then, as that user:

```bash
su - newsintel
git clone https://github.com/Krenar123/newsintel.git
cd newsintel
```

## 3. Secrets

Generated on the server, so they never travel:

```bash
python3 scripts/make_production_env.py --app-host newsintel.duckdns.org --api-host newsintel-api.duckdns.org --email you@example.com
```

It writes `.env.production` mode 600 and prints nothing secret. The
admin password is the only way into the console the first time:

```bash
grep SEED_ADMIN_PASSWORD .env.production
```

`AI_API_KEY` and the `SMTP_*` values stay blank until you add them.
The product runs without both: no chat answers and no email.

## 4. Up

```bash
docker compose --env-file .env.production -f docker-compose.production.yml -f docker-compose.caddy.yml up --build -d
```

First build takes several minutes. Caddy gets certificates for both
names on the first request, which needs port 80 and 443 open and DNS
already pointing here.

### Changing a hostname later means rebuilding, not restarting

`VITE_API_BASE_URL` is compiled into the dashboard's JavaScript by
Vite at **build** time — it is a build arg in `Dockerfile.frontend`,
not a runtime variable. So moving from a DuckDNS name to a real
domain is:

```bash
docker compose --env-file .env.production -f docker-compose.production.yml -f docker-compose.caddy.yml up --build -d frontend
```

Restarting the container is not enough and fails in a way that looks
like CORS: the dashboard loads and every request goes to the old
hostname.

## 5. Check it, before trusting it

```bash
docker compose --env-file .env.production -f docker-compose.production.yml exec api python scripts/validate_env.py --strict --check-db
```

```bash
docker compose --env-file .env.production -f docker-compose.production.yml exec api python scripts/repair_schema.py --apply
```

```bash
docker compose --env-file .env.production -f docker-compose.production.yml exec api python scripts/backfill_search_text.py --force
```

The third matters even on an empty database: rows written by an older
normaliser look indexed and quietly stop matching, and nothing fails
loudly when they do.

Then from your own machine:

```bash
python scripts/smoke_test.py --base-url https://newsintel-api.duckdns.org --email you@example.com --password THE_ADMIN_PASSWORD
```

## 6. The first sign-in asks for a code

`REQUIRE_SECOND_FACTOR_FOR_STAFF` defaults to **on**, so the seeded
admin account is asked to enrol an authenticator before it can reach
anything. That is deliberate and there is a screen for it. Have a
phone with Google Authenticator, 1Password or Aegis to hand before
you sign in the first time, and keep the secret it shows you: losing
it means another administrator has to clear the enrolment, and on a
one-administrator deployment there is no other administrator.

## 7. Ingestion

The scheduler container is already running on a fifteen-minute
cycle. To see whether it has done anything:

```bash
docker compose --env-file .env.production -f docker-compose.production.yml logs --tail 50 scheduler
```

And in the console, Admin → Live Ops reports `processing`: stored,
processed, pending. It stops reading "healthy" while anything is
pending, which is the signal that was missing when the corpus ran at
six per cent.

## 8. Backups, before there is anything to lose

Turn on the provider's automatic snapshots. Then, for a copy you can
restore anywhere:

```bash
docker compose --env-file .env.production -f docker-compose.production.yml exec -T db pg_dump -U newsintel newsintel | gzip > ~/newsintel-$(date +%F).sql.gz
```

**Restore it once, onto a throwaway server, before you need it.** A
backup nobody has restored is a hypothesis.

## What is still missing at this point

A deployment is not a product launch. Before a client pays:

- Macedonian counsel on the legal library.
- The Macedonian and Albanian read by a speaker.
- A privacy notice and terms.
- `AI_API_KEY`, or the chat cannot answer.
- SMTP, or no brief is delivered.

`docs/ROADMAP.md` Phase 4 has the list.
