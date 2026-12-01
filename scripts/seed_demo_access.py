#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Seed reads of a demo client's file by somebody other than the client.

Nothing else writes these: `client_data_access` fills up with the
client's own page loads the moment anybody uses the demo, and the
reads the record exists to surface -- a member of staff opening the
file, and a refused attempt by another account -- never appear unless
somebody does them.

    DATABASE_URL=sqlite:///demo.db python scripts/seed_demo_access.py --apply
"""

import argparse
import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from config import settings
from src.models.database import (
    Client, ClientDataAccess, User, UserRole,
    create_all_tables, get_engine, get_session_factory,
)

READS = [
    ("/api/v1/clients/{client_id}/dashboard", 6, 200),
    ("/api/v1/clients/{client_id}/incidents", 6, 200),
    ("/api/v1/clients/{client_id}/chat", 30, 200),
]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--client-email", default=None)
    args = parser.parse_args()

    engine = get_engine(settings.database_url)
    create_all_tables(engine)
    session = get_session_factory(engine)()
    try:
        query = session.query(User).filter(
            User.role == UserRole.CLIENT, User.client_id.isnot(None))
        if args.client_email:
            query = query.filter(User.email == args.client_email)
        needs_factor = {
            value.strip().lower()
            for value in (settings.require_second_factor_for_plans or "").split(",")
            if value.strip()
        }
        user = None
        for candidate in query.order_by(User.id).all():
            client = session.get(Client, candidate.client_id)
            if client and client.plan.value.lower() not in needs_factor:
                user = candidate
                break
        if user is None:
            print("No client a browser can sign in as. Run seed_demo_users.py.")
            return 1
        operator = session.query(User).filter(
            User.role.in_((UserRole.ANALYST, UserRole.ADMIN))).first()
        if operator is None:
            print("No staff account. Run setup_db.py --seed.")
            return 1

        print(f"client:   {user.email} (client {user.client_id})")
        print(f"operator: {operator.name}")
        print(f"would write {len(READS)} staff read(s) and 1 refused attempt")
        if not args.apply:
            print("\nReport only. Re-run with --apply to write.")
            return 0

        now = dt.datetime.now()
        for route, hours, status in READS:
            session.add(ClientDataAccess(
                client_id=user.client_id, user_id=operator.id,
                actor_role=operator.role.value.lower(), route=route,
                method="GET", status_code=status,
                at=now - dt.timedelta(hours=hours),
            ))
        # No user_id: what a refused attempt by somebody who never
        # authenticated looks like, and the row a NULL comparison in
        # the endpoint used to drop.
        session.add(ClientDataAccess(
            client_id=user.client_id, user_id=None, actor_role="client",
            route="/api/v1/clients/{client_id}/dashboard", method="GET",
            status_code=403, at=now - dt.timedelta(days=2),
        ))
        session.commit()
        print("\nWritten.")
        return 0
    finally:
        session.close()
        engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
