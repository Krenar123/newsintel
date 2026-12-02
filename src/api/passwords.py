# -*- coding: utf-8 -*-
"""One implementation of password hashing, for the API and for scripts.

There were four: the API's own pair, and a copy in each of
`setup_db.py`, `seed_demo_users.py` and `create_pilot_client.py`. They
agreed, on 2 December 2026, by luck rather than by construction --
each had been typed out again with the same algorithm, the same
iteration count and the same field order.

The failure that duplication invites is quiet in a way that matters
here: a script writes a hash the API cannot verify, nothing raises,
and the account simply refuses the right password. That is
indistinguishable, from the outside, from a mistyped password -- so
the first thing anyone does is type it again.

The format is `pbkdf2_sha256$<iterations>$<salt>$<hex digest>`. The
iteration count is read back out of the stored hash on verification,
so raising `ITERATIONS` here does not lock out accounts created
before the change; they keep verifying at the count they were written
with.
"""

import hashlib
import hmac
import secrets

ALGORITHM = "pbkdf2_sha256"
ITERATIONS = 120_000


def hash_password(password: str) -> str:
    """Hash a password for storage in `users.password_hash`."""
    salt = secrets.token_hex(16)
    digest = _digest(password, salt, ITERATIONS)
    return f"{ALGORITHM}${ITERATIONS}${salt}${digest}"


def verify_password(password: str, password_hash: str) -> bool:
    """Check a password against a stored hash.

    Returns False rather than raising on anything malformed: a hash
    column holding something unexpected is a failed sign-in, not a
    500 that tells the caller their input was interesting.
    """
    try:
        algorithm, iterations, salt, expected = password_hash.split("$", 3)
        if algorithm != ALGORITHM:
            return False
        return hmac.compare_digest(_digest(password, salt, int(iterations)), expected)
    except (ValueError, TypeError, AttributeError):
        return False


def _digest(password: str, salt: str, iterations: int) -> str:
    return hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        iterations,
    ).hex()
