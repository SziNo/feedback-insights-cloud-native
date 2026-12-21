"""Masking personal data before a text leaves the app for a provider.

E-mail addresses become `[email]`, phone numbers `[phone]`. The database keeps the
original text: the team needs it to answer the customer. A model does not need an
address or a number to tag a complaint, so it never gets one.

Regular expressions, not a library or a model: two well-defined shapes, a
deterministic result, and no dependency. The limits are known and written down
(apps/api/README.md): a phone number is only recognised when it starts with `+`
or `0` (international or a national trunk prefix), so a North American
`415-555-1234` is not masked. Real data from other countries needs more than this.
"""

import re

EMAIL_MASK = "[email]"
PHONE_MASK = "[phone]"

# local@domain.tld. The domain needs at least one dot, and a sentence's final dot
# is not part of it (each label must be followed by more characters).
_EMAIL = re.compile(r"(?<![\w.+-])[\w.+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")

# A candidate phone number: it starts with "+", "0" or "(0", goes on with digits,
# spaces, hyphens and brackets, and ends on a digit. Not after a letter, digit,
# hyphen or slash, so the tail of an order number (OM-2026-381802) or of a date
# never starts one. Dots are not separators: "call 020 7946 0123. 15 days" must
# not swallow the next sentence.
_PHONE_CANDIDATE = re.compile(r"(?<![\w\-/+])(?:\+|\(?0)[\d ()\-]{6,24}\d(?![\w\-])")

# E.164 allows at most 15 digits; fewer than 9 is a quantity, a price or a year.
_PHONE_MIN_DIGITS = 9
_PHONE_MAX_DIGITS = 15


def _phone(match: re.Match[str]) -> str:
    candidate = match.group(0)
    digits = sum(ch.isdigit() for ch in candidate)
    if _PHONE_MIN_DIGITS <= digits <= _PHONE_MAX_DIGITS:
        return PHONE_MASK
    return candidate


def mask_pii(text: str) -> str:
    """The text with every e-mail address and phone number replaced by a token."""
    # E-mail first: a long digit run inside an address must not become [phone].
    return _PHONE_CANDIDATE.sub(_phone, _EMAIL.sub(EMAIL_MASK, text))
