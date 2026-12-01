#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Seed an alert and some findings for the demo.

`seed_demo_data.py` creates clients and watchlists and
`seed_demo_articles.py` fills the corpus, but nothing created an
`Alert` or an `AlertNotification` -- so the Alerts page of the demo
had rules to look at and no record of any rule ever matching, which
is exactly the state the product was in before the findings panel
existed.

The alert is written under an **operator's** address with the
client's id in its criteria, because that is how they are really
created: staff set them up from inside the client's workspace. It is
also the case that used to serve a client a finding they could see
and could not clear, so the demo should carry it rather than the
easy one.

    DATABASE_URL=sqlite:///demo.db python scripts/seed_demo_alerts.py --apply

`--findings` controls how many unread rows are written. The browser
suite consumes one per project it runs (marking a finding read is one
of the things it checks), so the default leaves room for both the
desktop and the mobile pass with one to spare.
"""

import argparse
import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from config import settings
from src.models.database import (
    Article, Client, User, UserRole,
    create_all_tables, get_engine, get_session_factory,
)
from src.processing.alerts import (
    Alert, AlertChannel, AlertNotification, AlertType,
)

ALERT_NAME = "Attacks naming the principal"
OPERATOR = "operator@newsintel.local"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true",
                        help="Write. Without it, report what would be written.")
    parser.add_argument("--findings", type=int, default=4,
                        help="How many unread findings to write (default 4).")
    parser.add_argument("--client-email", default=None,
                        help="Which client to attach the alert to. Default: "
                             "the first client whose plan does not require a "
                             "second factor, since a browser cannot answer one.")
    args = parser.parse_args()

    engine = get_engine(settings.database_url)
    create_all_tables(engine)
    session = get_session_factory(engine)()
    try:
        user = _pick_client_user(session, args.client_email)
        if user is None:
            print("No client user found. Run seed_demo_users.py --apply first.")
            return 1
        client = session.get(Client, user.client_id)
        articles = session.query(Article).limit(4).all()
        if not articles:
            print("No articles. Run seed_demo_articles.py --apply first.")
            return 1

        alert = (
            session.query(Alert)
            .filter(Alert.name == ALERT_NAME, Alert.user_email == OPERATOR)
            .first()
        )
        existing = (
            session.query(AlertNotification)
            .filter(AlertNotification.alert_id == alert.id).count()
            if alert else 0
        )
        print(f"client: {client.name} ({user.email}, plan {client.plan.value})")
        print(f"alert:  {'exists' if alert else 'would create'} {ALERT_NAME!r}")
        print(f"findings: {existing} now, {args.findings} to write")
        if not args.apply:
            print("\nReport only. Re-run with --apply to write.")
            return 0

        if alert is None:
            alert = Alert(
                name=ALERT_NAME, user_email=OPERATOR,
                alert_type=AlertType.KEYWORD, channel=AlertChannel.IN_APP,
                criteria={"keywords": ["оставка", "корупција"],
                          "client_id": client.id},
                country_code=client.country_code or "mk",
            )
            session.add(alert)
            session.flush()
        else:
            alert.criteria = {**(alert.criteria or {}), "client_id": client.id}

        now = dt.datetime.now()
        for index in range(args.findings):
            # The first carries a sample -- more matched than are
            # listed -- because that distinction is the one the card
            # has to get right and the one a demo should show.
            sampled = index == 0
            shown = articles[:3] if sampled else articles
            session.add(AlertNotification(
                alert_id=alert.id, channel=AlertChannel.IN_APP,
                articles_matched=12 if sampled else len(shown),
                delivered=True, is_read=False,
                sent_at=now - dt.timedelta(hours=2 + index * 24),
                payload={
                    "message": "Matched on оставка",
                    "articles_shown": len(shown),
                    "articles": [
                        {"id": a.id, "title": a.title, "url": a.url,
                         "source": "Sloboden Pechat",
                         "reason": "keyword: оставка", "sentiment": -0.4}
                        for a in shown
                    ],
                },
            ))
        session.commit()
        print(f"\nWrote {args.findings} unread finding(s) on alert {alert.id}.")
        return 0
    finally:
        session.close()
        engine.dispose()


def _pick_client_user(session, email):
    """A client account a browser can actually sign in as.

    The Defence and Campaign plans require a second factor by
    default, and a test has no authenticator, so those accounts land
    on the enrolment screen instead of a dashboard.
    """
    query = session.query(User).filter(
        User.role == UserRole.CLIENT, User.client_id.isnot(None))
    if email:
        return query.filter(User.email == email).first()
    needs_factor = {
        value.strip().lower()
        for value in (settings.require_second_factor_for_plans or "").split(",")
        if value.strip()
    }
    for user in query.order_by(User.id).all():
        client = session.get(Client, user.client_id)
        if client and client.plan.value.lower() not in needs_factor:
            return user
    return None


if __name__ == "__main__":
    raise SystemExit(main())
