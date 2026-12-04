#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Write `.env.production` from the template, with real secrets.

Three passwords and a handful of hostnames stand between a checkout
and a running deployment, and typing them by hand is how a database
ends up with `replace-with-strong-random-password` on it. This fills
them in.

    python scripts/make_production_env.py \\
        --app-host newsintel-mk.duckdns.org \\
        --api-host newsintel-mk-api.duckdns.org \\
        --email you@example.com

Nothing is printed. The generated passwords go into the file and are
never echoed, because a terminal scrolls into a screenshot and a
screenshot ends up in a chat. Read them out of the file when you need
them:

    grep SEED_ADMIN_PASSWORD .env.production

The file is gitignored (`.env.*` with the two templates excepted).
Confirm that for yourself before the first commit after running this:

    git check-ignore -v .env.production
"""

import argparse
import re
import secrets
import string
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE = ROOT / ".env.production.example"
TARGET = ROOT / ".env.production"

# No quotes, no backslashes, no dollar signs: these land in a
# docker-compose environment and in a URL, and a shell-special
# character in a password is a debugging afternoon.
ALPHABET = string.ascii_letters + string.digits + "-_.~"


def password(length: int = 40) -> str:
    return "".join(secrets.choice(ALPHABET) for _ in range(length))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--app-host", required=True,
                        help="Hostname for the dashboard, no scheme.")
    parser.add_argument("--api-host", required=True,
                        help="Hostname for the API, no scheme.")
    parser.add_argument("--email", required=True,
                        help="Address for Let's Encrypt expiry notices "
                             "and the seeded admin account.")
    parser.add_argument("--force", action="store_true",
                        help="Overwrite an existing .env.production.")
    parser.add_argument("--output", type=Path, default=TARGET,
                        help="Where to write. The default is the one the "
                             "compose files read; a test writes elsewhere "
                             "so that checking this script cannot destroy "
                             "a live deployment's secrets.")
    args = parser.parse_args()
    target = args.output

    for name in (args.app_host, args.api_host):
        if "://" in name or "/" in name:
            print(f"--app-host/--api-host take a hostname, not a URL: {name}")
            return 2

    if target.exists() and not args.force:
        print(f"{target} already exists. Re-run with --force to replace it, "
              "but read it first: replacing the database password without "
              "also resetting the database locks you out of your own data.")
        return 1

    text = TEMPLATE.read_text(encoding="utf-8")
    db_password = password()

    replacements = {
        "PUBLIC_FRONTEND_URL": f"https://{args.app_host}",
        "PUBLIC_API_URL": f"https://{args.api_host}",
        "CORS_ORIGINS": f"https://{args.app_host}",
        "VITE_API_BASE_URL": f"https://{args.api_host}",
        "POSTGRES_PASSWORD": db_password,
        "DATABASE_URL": (
            f"postgresql://newsintel:{db_password}@db:5432/newsintel"
        ),
        "SEED_ADMIN_EMAIL": args.email,
        "SEED_ADMIN_PASSWORD": password(28),
        # Read by the TLS overlay. These live in the template now, so
        # they are replaced in place; appending them, as this script
        # used to, would leave the file with two APP_HOST lines and
        # whichever one wins deciding what Caddy asks a certificate
        # authority for.
        "APP_HOST": args.app_host,
        "API_HOST": args.api_host,
        "TLS_EMAIL": args.email,
    }
    for key, value in replacements.items():
        text, count = re.subn(
            rf"^{re.escape(key)}=.*$", f"{key}={value}", text,
            count=1, flags=re.MULTILINE,
        )
        if not count:
            text += f"\n{key}={value}"

    target.write_text(text, encoding="utf-8")
    target.chmod(0o600)
    print(f"Wrote {target} (mode 600).")
    print("Two passwords were generated and deliberately not printed.")
    print("The admin one is the only way into the console the first time:")
    print("  grep SEED_ADMIN_PASSWORD .env.production")
    print()
    print("Still blank, and only you can fill them:")
    print("  AI_API_KEY        -- the Haiku extraction arm and the chat")
    print("  SMTP_*            -- the brief and the newsletter")
    print("  FACEBOOK_ACCESS_TOKEN")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
