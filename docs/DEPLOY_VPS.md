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

**Recommended: Hetzner CPX22** — 2 vCPU, 4 GB, 80 GB disk, €16.49 a
month in their Nuremberg or Helsinki regions. §2 has the measurements
behind both the memory and the disk; neither has slack to give.

## 0. The code has to be on GitHub

The server clones from GitHub, so anything not pushed is not
deployed. The remote caught up on 1 December 2026 and is kept
current since.

```bash
git push origin main
```

If it asks for a password, GitHub no longer accepts one: make a
personal access token with `repo` scope and paste that instead, or
switch the remote to SSH.

**Before every push, confirm that no secret is going out.** The
repository is public:

```bash
git check-ignore -v .env.production
```

That must print a match. If it prints nothing, stop.

## 1. A hostname, free for now

Two names are needed, one for the dashboard and one for the API.
DuckDNS gives them away and works with Let's Encrypt.

**Check they are free before you pick them.** DuckDNS is one global
namespace, and a plain name is probably gone — on 4 December 2026
`newsintel.duckdns.org` was already registered to a stranger,
pointing at 5.189.139.142. An unregistered name answers with
nothing, so:

```bash
dig +short newsintel-mk.duckdns.org newsintel-mk-api.duckdns.org
```

Silence means both are yours to take. Any address means somebody
has it, and you need a different pair. Do not skip this: Caddy will
cheerfully ask Let's Encrypt for a certificate on a name you do not
control, and the error it gets back is about validation, not about
ownership.

Then:

1. Sign in at duckdns.org with GitHub.
2. Create both, for example `newsintel-mk` and `newsintel-mk-api`.
3. Point both at the **server's** IPv4 address.

Step 3 has a trap: the DuckDNS page pre-fills "current ip" with the
address *you* are browsing from, and the button next to it says
update. Replace it with the server's address, or you publish your
own connection to the internet and Caddy gets nowhere.

Both names resolving to the same box is correct — Caddy routes by
name.

Choose something you can live with for the length of the pilot. The
dashboard compiles its API hostname in at build time, so changing
either name later means rebuilding the frontend image, not
restarting it (§4).

## 2. The server

### Buying it

An SSH key first, on your own Mac. Password logins to a public IP
are guessed at continuously; a key removes that entirely.

```bash
ssh-keygen -t ed25519 -C "newsintel" -f ~/.ssh/id_ed25519_newsintel
```

Set a passphrase. Then copy the public half, which is the part that is
safe to paste anywhere:

```bash
cat ~/.ssh/id_ed25519_newsintel.pub
```

**A key under its own name is not offered automatically**, and this
is worth doing now rather than discovering later. `ssh` only tries
`id_ed25519`, `id_rsa` and `id_ecdsa` unless told otherwise, so with
the key above `ssh root@THE_IP` never offers it, falls through to
asking for a password that was never set, and reports `Permission
denied (publickey,password)` — which reads like the key was rejected
when it was never sent. Write it down once instead:

```bash
printf '\nHost newsintel\n    HostName THE_SERVER_IP\n    User root\n    IdentityFile ~/.ssh/id_ed25519_newsintel\n    IdentitiesOnly yes\n' >> ~/.ssh/config
```

Fill in the address once the server exists, and from then on the whole
of this runbook is reachable as `ssh newsintel`.

At `console.hetzner.cloud`: new project, then **Add Server**.

| Field | Choose |
|---|---|
| Location | Nuremberg or Helsinki |
| Image | Ubuntu 26.04 LTS |
| Type | **Shared vCPU, CPX22** (2 vCPU, 4 GB, 80 GB) |
| Networking | IPv4 and IPv6 |
| SSH key | paste the public half from above |
| Firewall | create one: inbound TCP **22, 80, 443**, nothing else |
| Backups | tick it, 20% of the price, about €1.60 |

**€16.49 a month** (checked against Hetzner's line-up on 4 December
2026; it was renumbered, and an earlier draft of this file said CPX21
at ~€8, which no longer exists).

Both numbers in that row are load-bearing, and the cheaper CPX12 at
€9.49 fails on each:

- **80 GB, not 40.** The corpus grows ~36 GB a year — measured, at
  41 KB an article and ~2,500 a day. 40 GB fills during year two,
  and moving a database to a bigger disk is a bad afternoon.
- **4 GB, not 2.** Measured on 4 December: one Python process with
  both spaCy NER models loaded reaches **486 MB**, and an API worker
  before any of that is 215 MB. Production runs two API workers, the
  scheduler with the models, and PostgreSQL. 2 GB would also have to
  survive the first build, where `npm ci` plus `vite build` and a
  pip install with `build-essential` are the peak.

Leave the firewall at those three ports. PostgreSQL is not published
by the compose file at all and the API and dashboard sit on the
loopback, but a firewall that says the same thing costs nothing.

### Pointing the names at it

Back at duckdns.org, put the server's IPv4 address against both
names. Check from your own Mac before going further, because Caddy
cannot get a certificate for a name that does not resolve yet:

```bash
dig +short newsintel-mk.duckdns.org newsintel-mk-api.duckdns.org
```

Both must print the server's address.

### Setting it up

```bash
ssh newsintel
```

```bash
apt update && apt upgrade -y
```

```bash
apt install -y docker.io docker-compose-v2 docker-buildx git
```

**The package is `docker-compose-v2`, not `docker-compose-plugin`.**
`docker-compose-plugin` is the name in Docker's own apt repository at
download.docker.com; Ubuntu's archive does not have it, and an earlier
draft of this file said it. It fails with `Unable to locate package`
at the very first thing you do on the server.

Verified 4 December 2026 against both releases, because the name is
the kind of thing that gets renamed and this file had it wrong once:

| | 24.04 (noble) | 26.04 (deployed) |
|---|---|---|
| `docker.io` | 29.1.3 | 29.1.3 |
| `docker-compose-v2` | 2.24.6 | 2.40.3 |
| `docker-buildx` | 0.20.1 | 0.30.1 |
| `docker-compose-plugin` | absent | absent |

The 26.04 column was read with `apt-cache policy` on the running
server, not from a package index. All three are in **universe**,
enabled by default on Hetzner's Ubuntu image. `docker.io` only
*suggests* buildx, so name it: compose v2 builds through BuildKit and
the build is most of §4.

```bash
systemctl enable --now docker
```

Confirm all three are actually there before going further, because the
next failure is twenty minutes later and looks like something else:

```bash
docker --version && docker compose version && docker buildx version
```

### Swap, before the first build

The image has none, and 4 GB is enough to *run* this but tight while
`npm ci` and `vite build` are going. An out-of-memory kill during a
Docker build prints `Killed` or `exit code 137` and says nothing about
memory, which is a bad thing to debug at the end of a long evening.
Two gigabytes of swap costs nothing and the box will not touch it once
the build is done:

```bash
fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile
```

```bash
echo '/swapfile none swap sw 0 0' >> /etc/fstab
```

The second line is what keeps it after a reboot.

### The user it runs as

Then an unprivileged user to run it as:

```bash
adduser --disabled-password --gecos "" newsintel
```

```bash
usermod -aG docker newsintel
```

Group membership is read at login, so become that user freshly — `su -`,
with the dash:

```bash
su - newsintel
```

```bash
git clone https://github.com/Krenar123/newsintel.git && cd newsintel
```

The repository is public, so this needs no credentials.

## 3. Secrets

Generated on the server, so they never travel:

```bash
python3 scripts/make_production_env.py --app-host newsintel-mk.duckdns.org --api-host newsintel-mk-api.duckdns.org --email you@example.com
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

A one-shot `bootstrap` container runs before anything serves
traffic. It creates the schema, loads the 44 configured sources and
creates the administrator, and the API and the scheduler will not
start until it has succeeded. Read what it did:

```bash
docker compose --env-file .env.production -f docker-compose.production.yml logs bootstrap
```

It should end with a line like `Ready: 1 administrator(s), 44 active
source(s).` It is idempotent, so it runs again on every `up` and
does nothing on all but the first.

**Why this is a step and not a footnote.** Before 2 December 2026 it
did not exist, and a stack brought up by the instructions above
produced a correct 42-table schema, **no user and no source**. The
administrator this runbook tells you to sign in as answered `401
Invalid email or password` -- the message you get for a typo, on a
password you never typed -- and the scheduler woke every fifteen
minutes to read a list of nothing. Both states are silent. The
seeding had always existed, in `scripts/setup_db.py --seed`; nothing
ran it and nothing said so.

An existing administrator is never given a new password by a later
run. If it were, every `up` would hand the deployment back to
whatever `SEED_ADMIN_PASSWORD` says on that box.

**Know what this costs you on a redeploy.** If a release adds a
migration and the schema has not been moved forward, the bootstrap
refuses and the API does not start — the site is down until you run
the repair it prints. That is deliberate. Serving over a schema
missing the columns four features read is how this project spent
eight revisions in a state nobody designed, and it was silent the
whole time. `--allow-drift` overrides it if you have read what is
missing and judged it harmless.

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

That one now checks the deployment is *usable*, not merely reachable:
it fails if there is no active administrator or no active source.
Both were reported healthy on the deploy that had neither.

Then the schema, in report mode — **no `--apply`**:

```bash
docker compose --env-file .env.production -f docker-compose.production.yml exec api python scripts/repair_schema.py
```

On a first deploy the bootstrap has already stamped the head and this
prints nothing to do. Earlier drafts of this file said `--apply`
here, which on PostgreSQL always answers:

```
Refused: No file to copy on a postgresql database.
```

That is the backup guard doing its job, not a failure, but it reads
like one at the end of a deploy. Only reach for `--apply` when the
report above actually lists something missing, and then take a
provider snapshot first and say so:

```bash
docker compose --env-file .env.production -f docker-compose.production.yml exec api python scripts/repair_schema.py --apply --snapshot-taken
```

Last:

```bash
docker compose --env-file .env.production -f docker-compose.production.yml exec api python scripts/backfill_search_text.py --force
```

That matters even on an empty database: rows written by an older
normaliser look indexed and quietly stop matching, and nothing fails
loudly when they do.

Then from your own machine:

```bash
python scripts/smoke_test.py --base-url https://newsintel-mk-api.duckdns.org --email you@example.com --password THE_ADMIN_PASSWORD
```

## 6. The first sign-in asks for a code

The account is `SEED_ADMIN_EMAIL` and the password is
`SEED_ADMIN_PASSWORD`, both in `.env.production`, neither ever
printed:

```bash
grep SEED_ADMIN .env.production
```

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

**Restore it once, before you need it.** A backup nobody has restored
is a hypothesis — and on 4 December 2026 this one was false. The dump
succeeded, the file was 1.8 MB and looked perfectly healthy, and
`pg_restore` refused it:

```
pg_restore: error: unrecognized configuration parameter "transaction_timeout"
```

The api image had PostgreSQL client 17 (Debian 13's default) against
this compose file's server 16, and a 17 dump carries a setting 16 does
not know. Both are pinned now and `backup_database.py` refuses to
write a dump across a version gap, but prove it on your own
deployment rather than taking this paragraph's word for it:

```bash
docker compose --env-file .env.production -f docker-compose.production.yml exec -T api createdb -h db -U newsintel restore_check
```

```bash
docker compose --env-file .env.production -f docker-compose.production.yml exec -T api pg_restore --no-owner --no-privileges -h db -U newsintel -d restore_check /app/data/backups/THE_FILE.dump
```

Restoring into a *new* database rather than over the live one is the
point: `scripts/restore_database.py` restores into whatever
`DATABASE_URL` names, which in production is the database you are
trying to protect. Then compare, and drop it:

```bash
docker compose --env-file .env.production -f docker-compose.production.yml exec -T api dropdb -h db -U newsintel restore_check
```

Count rows, not tables. An empty schema restores beautifully.

## When it does not come up

Three failures account for most first deploys, and none of them says
what it is.

**Caddy exits immediately, or there is no TLS.** Two containers
cannot hold host port 80. The dashboard is published on the loopback
at `FRONTEND_PUBLIC_PORT`, which must not be 80; the template said
80 until 2 December 2026, so a `.env.production` generated before
that will collide. Check it:

```bash
grep FRONTEND_PUBLIC_PORT .env.production
```

**A certificate error on both names.** Caddy substitutes `APP_HOST`
and `API_HOST` at runtime and a site block with an empty address is
not a site. `scripts/make_production_env.py` writes all three
(`TLS_EMAIL` as well); a hand-copied template may not have them.

**The dashboard loads and every request fails, looking like CORS.**
`VITE_API_BASE_URL` is compiled in at build time. Rebuild the
frontend image, as in §4 above; restarting it changes nothing.

For anything else, the bootstrap log is the first place to look: it
refuses to let the API start over a schema that is behind the
models, and prints the repair command when it does.

## What is still missing at this point

A deployment is not a product launch. Before a client pays:

- Macedonian counsel on the legal library.
- The Macedonian and Albanian read by a speaker.
- A privacy notice and terms.
- `AI_API_KEY`, or the chat cannot answer.
- SMTP, or no brief is delivered.

`docs/ROADMAP.md` Phase 4 has the list.
