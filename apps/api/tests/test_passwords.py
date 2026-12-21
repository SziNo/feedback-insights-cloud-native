"""Password hashing and the policy, without a database."""

import pytest
from argon2 import PasswordHasher, Type, extract_parameters

from feedback_insights.auth import passwords


def test_hash_verifies_and_is_salted() -> None:
    first = passwords.hash_password("correct-horse-battery")
    second = passwords.hash_password("correct-horse-battery")
    assert first != second  # a new salt each time
    assert passwords.verify_password(first, "correct-horse-battery")
    assert not passwords.verify_password(first, "Correct-horse-battery")


def test_a_broken_hash_is_a_failed_check_not_a_crash() -> None:
    assert not passwords.verify_password("not-a-hash", "anything")


def test_the_default_is_argon2id_with_the_rfc_9106_low_memory_profile() -> None:
    passwords.set_hasher(PasswordHasher())
    params = extract_parameters(passwords.hash_password("correct-horse-battery"))
    assert params.type is Type.ID
    assert params.memory_cost == 64 * 1024  # KiB
    assert params.time_cost == 3


def test_hashes_with_other_parameters_need_a_rehash() -> None:
    cheap = passwords.hash_password("correct-horse-battery")  # the tests' cheap hasher
    passwords.set_hasher(PasswordHasher())
    assert passwords.needs_rehash(cheap)
    assert not passwords.needs_rehash(passwords.hash_password("correct-horse-battery"))


def test_burn_time_runs_a_real_check() -> None:
    passwords.burn_time("anything")  # must not raise, whatever the input


@pytest.mark.parametrize(
    ("password", "ok"),
    [
        ("x" * 11, False),
        ("x" * 12, True),
        ("x" * 128, True),
        ("x" * 129, False),
        ("my-username-1", False),
        ("  My-Username-1 ", False),
        ("correct horse battery staple", True),  # no composition rules
    ],
)
def test_policy(password: str, ok: bool) -> None:
    assert (passwords.policy_problem(password, "my-username-1") is None) is ok
