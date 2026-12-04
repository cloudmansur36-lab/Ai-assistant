"""Phone number normalisation for Indian and international numbers.

Deliberately dependency-free: libphonenumber is heavy for a single-owner
deployment and the rules we need are narrow (E.164 output, India default).
"""
from __future__ import annotations

import re

_DIGITS = re.compile(r"\D+")
_E164 = re.compile(r"^\+[1-9]\d{7,14}$")


def normalize(number: str, default_country: str = "91") -> str:
    raw = (number or "").strip()
    if not raw:
        return ""
    if raw.startswith("+"):
        digits = _DIGITS.sub("", raw)
        return f"+{digits}"
    digits = _DIGITS.sub("", raw)
    if not digits:
        return ""
    if digits.startswith("00"):
        return f"+{digits[2:]}"
    if len(digits) == 10:
        return f"+{default_country}{digits}"
    if len(digits) == 11 and digits.startswith("0"):
        return f"+{default_country}{digits[1:]}"
    if len(digits) == 12 and digits.startswith(default_country):
        return f"+{digits}"
    return f"+{digits}" if len(digits) > 10 else f"+{default_country}{digits}"


def is_valid_e164(number: str) -> bool:
    return bool(_E164.match(number or ""))
