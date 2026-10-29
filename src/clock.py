"""One source of "now" for the whole application.

Every stored timestamp column is a naive ``DateTime``, so the values read
back out of one are naive too. Returning an aware datetime here would make
every comparison against a stored value raise TypeError, so ``utc_now`` keeps
the contract ``datetime.utcnow()`` had -- UTC, no tzinfo -- and only replaces
the deprecated call behind it. Moving the application to aware datetimes
means changing the columns and this function in one piece of work, which is
why the decision lives in one place now.
"""

import datetime


def utc_now() -> datetime.datetime:
    """The current UTC time, without tzinfo, matching the stored columns."""
    return datetime.datetime.now(datetime.UTC).replace(tzinfo=None)
