"""Validation of client contact data: name and phone (stage 4)."""

import re
from typing import Optional

NAME_MIN_LENGTH = 2
NAME_MAX_LENGTH = 64
# Letters (Cyrillic and Latin), spaces, hyphen and apostrophe; no digits.
NAME_PATTERN = re.compile(
    r"^[А-Яа-яЁёA-Za-z]+(?:[-' ][А-Яа-яЁёA-Za-z]+)*$"
)

# Optional leading '+', then 9-20 chars of digits/separators.
PHONE_PATTERN = re.compile(r"^\+?[\d\s()-]{9,20}$")


def validate_name(raw: str) -> Optional[str]:
    """Return the normalized name or None if the format is invalid."""
    name = (raw or "").strip()
    if len(name) < NAME_MIN_LENGTH or len(name) > NAME_MAX_LENGTH:
        return None
    if not NAME_PATTERN.match(name):
        return None
    return name


def validate_phone(raw: str) -> Optional[str]:
    """Return the normalized phone (+7XXXXXXXXXX) or None if invalid."""
    phone = (raw or "").strip()
    if not PHONE_PATTERN.match(phone):
        return None
    digits = re.sub(r"\D", "", phone)
    if len(digits) == 11 and digits[0] in ("7", "8"):
        digits = "7" + digits[1:]
    elif len(digits) == 10 and digits[0] not in ("7", "8"):
        # local number without the country code
        digits = "7" + digits
    if len(digits) != 11:
        return None
    return "+" + digits
