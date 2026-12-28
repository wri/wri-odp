# encoding: utf-8
"""Password-reset request throttling for AUTH-03.

``password_reset`` accepted unlimited unauthenticated requests. This module
counts requests per email and per client IP and returns a lockout once the
threshold is crossed.
"""
from __future__ import annotations

import json
from typing import Any

import ckan.plugins.toolkit as toolkit

from ckanext.wri.logic import login_guard

DEFAULT_MAX_EMAIL_REQUESTS = 3
DEFAULT_MAX_IP_REQUESTS = 10
DEFAULT_WINDOW_SECONDS = 15 * 60
DEFAULT_LOCKOUT_SECONDS = 15 * 60
LOCKOUT_MESSAGE = "Too many password reset requests. Try again later."


def _config_int(key: str, default: int) -> int:
    raw = toolkit.config.get(key, default)
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return default
    return value if value > 0 else default


def max_email_requests() -> int:
    return _config_int(
        "ckanext.wri.password_reset.max_email_requests",
        DEFAULT_MAX_EMAIL_REQUESTS,
    )


def max_ip_requests() -> int:
    return _config_int(
        "ckanext.wri.password_reset.max_ip_requests",
        DEFAULT_MAX_IP_REQUESTS,
    )


def window_seconds() -> int:
    return _config_int(
        "ckanext.wri.password_reset.window_seconds", DEFAULT_WINDOW_SECONDS
    )


def lockout_seconds() -> int:
    return _config_int(
        "ckanext.wri.password_reset.lockout_seconds", DEFAULT_LOCKOUT_SECONDS
    )


def _req_email_key(email: str) -> str:
    return f"wri:reset:req:email:{email}"


def _req_ip_key(ip: str) -> str:
    return f"wri:reset:req:ip:{ip}"


def _lock_email_key(email: str) -> str:
    return f"wri:reset:lock:email:{email}"


def _lock_ip_key(ip: str) -> str:
    return f"wri:reset:lock:ip:{ip}"


# CKAN core serves /api/action and /api/3/action. The WRI API blueprint also
# registers /api/1, /api/2, and /3 aliases for the same Action API.
_RESET_API_SUFFIXES = (
    "/api/action/password_reset",
    "/api/1/action/password_reset",
    "/api/2/action/password_reset",
    "/api/3/action/password_reset",
    "/3/action/password_reset",
)


def is_reset_api_path(path: str) -> bool:
    normalized = path.rstrip("/")
    return any(normalized.endswith(suffix) for suffix in _RESET_API_SUFFIXES)


def email_from_request(request) -> str:
    payload: dict[str, Any] = {}
    if request.is_json:
        payload = request.get_json(silent=True) or {}
    elif request.data:
        try:
            payload = json.loads(request.data.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            payload = {}
    if not payload:
        payload = login_guard.json_form_payload(request.form)
    email = payload.get("email") if isinstance(payload, dict) else None
    if not email:
        email = request.form.get("email")
    return login_guard.normalize_account(email if isinstance(email, str) else "")


def retry_after(email: str, ip: str) -> int:
    """Seconds until the caller may try again, or 0 if not locked."""
    remaining = login_guard._ttl(_lock_ip_key(ip))
    if email:
        remaining = max(remaining, login_guard._ttl(_lock_email_key(email)))
    return remaining


def record_request(email: str, ip: str) -> int:
    """Count a reset request and lock if a threshold is crossed.

    Returns lockout seconds when this request caused a lock. The current
    request is still allowed; later requests see ``retry_after``.
    """
    window = window_seconds()
    lock_for = lockout_seconds()
    locked_for = 0

    if email:
        email_count = login_guard._incr(_req_email_key(email), window)
        if email_count >= max_email_requests():
            login_guard._set(_lock_email_key(email), 1, lock_for)
            locked_for = max(locked_for, lock_for)

    ip_count = login_guard._incr(_req_ip_key(ip), window)
    if ip_count >= max_ip_requests():
        login_guard._set(_lock_ip_key(ip), 1, lock_for)
        locked_for = max(locked_for, lock_for)

    return locked_for


def too_many_requests_response(retry_after_seconds: int):
    return login_guard.too_many_requests_response(
        retry_after_seconds, True, LOCKOUT_MESSAGE
    )
