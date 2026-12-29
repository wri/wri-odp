# encoding: utf-8
"""Time-based one-time passwords for the password login second factor."""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import struct
import time
from typing import Optional
from urllib.parse import quote

TOTP_DIGITS = 6
TOTP_STEP_SECONDS = 30
TOTP_WINDOW = 1
ISSUER = "WRI Data Explorer"


def generate_secret() -> str:
    return base64.b32encode(os.urandom(20)).decode("ascii").rstrip("=")


def _normalize_secret(secret: str) -> bytes:
    padded = secret.strip().upper()
    padded += "=" * ((8 - len(padded) % 8) % 8)
    return base64.b32decode(padded, casefold=True)


def hotp(secret: str, counter: int, digits: int = TOTP_DIGITS) -> str:
    digest = hmac.new(
        _normalize_secret(secret),
        struct.pack(">Q", counter),
        hashlib.sha1,
    ).digest()
    offset = digest[-1] & 0x0F
    code = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return str(code % (10**digits)).zfill(digits)


def totp(
    secret: str,
    for_time: Optional[int] = None,
    step: int = TOTP_STEP_SECONDS,
    digits: int = TOTP_DIGITS,
) -> str:
    timestamp = int(time.time() if for_time is None else for_time)
    return hotp(secret, timestamp // step, digits)


def verify_totp(
    secret: str,
    code: str,
    for_time: Optional[int] = None,
    window: int = TOTP_WINDOW,
) -> bool:
    if not isinstance(code, str):
        return False
    candidate = code.strip().replace(" ", "")
    if not candidate.isdigit() or len(candidate) != TOTP_DIGITS:
        return False
    timestamp = int(time.time() if for_time is None else for_time)
    for offset in range(-window, window + 1):
        expected = totp(secret, timestamp + offset * TOTP_STEP_SECONDS)
        if hmac.compare_digest(expected, candidate):
            return True
    return False


def provisioning_uri(secret: str, account: str) -> str:
    label = quote(f"{ISSUER}:{account}")
    return (
        f"otpauth://totp/{label}?secret={secret}&issuer={quote(ISSUER)}"
        f"&digits={TOTP_DIGITS}&period={TOTP_STEP_SECONDS}"
    )
