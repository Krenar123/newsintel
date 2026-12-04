"""Printing a database URL without printing the password in it.

Every script that reports which database it is about to touch used to
print `settings.database_url` directly. In development that is
`sqlite:///data/newsintel.db` and carries nothing, which is why this
went unnoticed for the life of the project. In production it is
`postgresql://newsintel:<forty characters of secret>@db:5432/newsintel`,
and the first thing a deployment check did was put it on a terminal --
where it is read over a shoulder, pasted into a chat while asking for
help, and captured in a screenshot.

The host, port, database and user are all useful for telling two
databases apart. The password never is.
"""

from urllib.parse import urlsplit, urlunsplit

MASK = "***"


def redact_url(url: str) -> str:
    """`url` with the password replaced by `***`.

    Anything unparseable is reduced to a placeholder rather than
    returned as-is: a URL this cannot read is exactly the one whose
    shape nobody checked, and assuming it is safe is how the password
    gets printed.
    """
    if not url:
        return ""
    try:
        parts = urlsplit(url)
    except ValueError:
        return "<unparseable database url>"

    try:
        password = parts.password
    except ValueError:
        return "<unparseable database url>"

    if not password:
        return url

    host = parts.hostname or ""
    if ":" in host:                      # IPv6 literal
        host = f"[{host}]"
    if parts.port:
        host = f"{host}:{parts.port}"

    user = parts.username or ""
    netloc = f"{user}:{MASK}@{host}" if user else f"{MASK}@{host}"
    return urlunsplit((parts.scheme, netloc, parts.path, parts.query, parts.fragment))
