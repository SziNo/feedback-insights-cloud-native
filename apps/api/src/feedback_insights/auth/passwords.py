"""Password hashing (argon2id) and the password policy.

argon2-cffi's defaults follow RFC 9106's low-memory profile (64 MiB, 3 passes).
A hash written with older parameters is replaced at the next successful login
(`needs_rehash`), so raising the cost later needs no migration.
"""

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

# NIST SP 800-63B: length matters, composition rules ("one digit, one symbol") do
# not. The upper limit keeps a megabyte "password" from tying up the hasher.
MIN_LENGTH = 12
MAX_LENGTH = 128

_hasher = PasswordHasher()
_dummy_hash: str | None = None


def set_hasher(hasher: PasswordHasher) -> None:
    """For the tests: cheap parameters make hundreds of logins take no time."""
    global _hasher, _dummy_hash
    _hasher = hasher
    _dummy_hash = None


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except VerificationError, InvalidHashError:
        return False


def needs_rehash(password_hash: str) -> bool:
    return _hasher.check_needs_rehash(password_hash)


def burn_time(password: str) -> None:
    """Verify against a throwaway hash, for a username that does not exist.

    Without it, an unknown username would be refused in microseconds and a known
    one after a full argon2 check: the timing alone would tell which usernames
    exist.
    """
    global _dummy_hash
    if _dummy_hash is None:
        _dummy_hash = _hasher.hash("not-a-real-password-only-for-timing")
    verify_password(_dummy_hash, password)


def policy_problem(password: str, username: str) -> str | None:
    """Why the password is not acceptable, or None."""
    if len(password) < MIN_LENGTH:
        return f"The password must be at least {MIN_LENGTH} characters long."
    if len(password) > MAX_LENGTH:
        return f"The password must be at most {MAX_LENGTH} characters long."
    if password.strip().casefold() == username.strip().casefold():
        return "The password must not be the username."
    return None
