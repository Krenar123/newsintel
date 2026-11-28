"""Time-based one-time passwords, RFC 6238, from the standard library.

Why not a dependency
--------------------
The algorithm is HMAC of a counter, truncated. It is about twenty
lines, it is specified with published test vectors, and those vectors
are checked in tests/test_two_factor.py. A dependency here would be
twenty lines of someone else's code plus a supply-chain surface on the
one path that decides whether a stranger can read a politician's
attack list.

What this is for
----------------
docs/PRODUCT_DIRECTION.md gap C: this product holds, for a political
figure, a list of everybody attacking them and drafts of what they
intend to say. A password alone is the only thing between that and
whoever phished it.

What it deliberately does not do
--------------------------------
No secret is ever logged, returned after enrolment, or accepted from a
client. The server generates it once, shows it once, and from then on
holds only the secret and compares codes.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import struct
import time
import urllib.parse

#: Codes are six digits over thirty seconds, which is what every
#: authenticator app assumes when it is handed a bare otpauth URI.
DIGITS = 6
PERIOD = 30

#: One step either side of now. Phone clocks drift and people type
#: slowly; two steps would double the window a stolen code is usable
#: in, for very little gain in usability.
DRIFT_STEPS = 1

#: 160 bits, the RFC's own recommendation for HMAC-SHA1 keys.
SECRET_BYTES = 20


def new_secret() -> str:
    """A fresh base32 secret, in the form authenticator apps expect."""
    return base64.b32encode(secrets.token_bytes(SECRET_BYTES)).decode("ascii").rstrip("=")


def _code_at(secret: str, counter: int, digits: int = DIGITS) -> str:
    key = base64.b32decode(secret.upper() + "=" * (-len(secret) % 8), casefold=True)
    digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    (truncated,) = struct.unpack(">I", digest[offset:offset + 4])
    return str((truncated & 0x7FFFFFFF) % (10 ** digits)).zfill(digits)


def code_now(secret: str, *, at: float | None = None, digits: int = DIGITS) -> str:
    """The code an authenticator app is showing right now."""
    moment = time.time() if at is None else at
    return _code_at(secret, int(moment // PERIOD), digits)


def verify(secret: str, code: str, *, at: float | None = None) -> bool:
    """Whether a submitted code matches, allowing one step of drift.

    Compared with `compare_digest`: a plain `==` on a six-digit string
    leaks its answer in timing, and the thing being guessed only has a
    million values.
    """
    candidate = (code or "").strip().replace(" ", "")
    if not candidate.isdigit() or len(candidate) != DIGITS:
        return False
    moment = time.time() if at is None else at
    step = int(moment // PERIOD)
    for drift in range(-DRIFT_STEPS, DRIFT_STEPS + 1):
        if hmac.compare_digest(_code_at(secret, step + drift), candidate):
            return True
    return False


def provisioning_uri(secret: str, *, account: str, issuer: str = "NewsIntel") -> str:
    """The otpauth:// URI an authenticator app scans.

    The account is the email, which is what makes the entry
    identifiable in somebody's phone. It never goes anywhere else.
    """
    label = urllib.parse.quote(f"{issuer}:{account}")
    query = urllib.parse.urlencode({
        "secret": secret,
        "issuer": issuer,
        "algorithm": "SHA1",
        "digits": DIGITS,
        "period": PERIOD,
    })
    return f"otpauth://totp/{label}?{query}"
