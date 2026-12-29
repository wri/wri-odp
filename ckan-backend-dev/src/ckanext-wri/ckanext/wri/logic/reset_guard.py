# encoding: utf-8
"""Password-reset request throttling for AUTH-03.

``password_reset`` accepted unlimited unauthenticated requests. This module
counts requests per email and per client IP and returns a lockout once the
threshold is crossed.
"""
from __future__ import annotations

import json
import logging
from typing import Any

import ckan.plugins.toolkit as toolkit

from ckanext.wri.logic import login_guard

log = logging.getLogger(__name__)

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


def is_reset_api_path(path: str) -> bool:
    return login_guard.is_action_api_path(path, "password_reset")


def is_reset_web_path(path: str) -> bool:
    """Match CKAN core's reset request form, which also sends reset mail."""
    return path.rstrip("/").endswith("/user/reset")


def canonical_reset_email(identifier: Any) -> str:
    """Map a reset identifier to the recipient email when the user is known.

    The core form accepts an email, username, or user ID. Keying limits on
    the submitted value would let a username bypass a lock on that user's
    mailbox. Unknown identifiers keep their normalized value.
    """
    identifier = login_guard.normalize_account(identifier)
    if not identifier or "@" in identifier:
        return identifier
    try:
        from ckan import model

        user_obj = model.User.get(identifier)
        if user_obj is not None and user_obj.email:
            return login_guard.normalize_account(user_obj.email)
    except Exception:
        log.debug("Could not resolve reset identifier", exc_info=True)
    return identifier


def email_from_request(request) -> str:
    if is_reset_web_path(request.path):
        # The core form accepts an email address or a username in ``user``.
        return canonical_reset_email(request.form.get("user"))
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


def _reserve(email: str, ip: str) -> tuple[int, int, int]:
    """Increment email and IP counters and lock when a threshold is reached.

    Returns ``(email_count, ip_count, locked_for)``. ``email_count`` is 0
    when the request has no email key. Redis ``INCR`` serializes workers,
    so each caller sees a unique count.
    """
    window = window_seconds()
    lock_for = lockout_seconds()
    locked_for = 0
    email_count = 0

    if email:
        email_count = login_guard._incr(_req_email_key(email), window)
        if email_count >= max_email_requests():
            login_guard._set(_lock_email_key(email), 1, lock_for)
            locked_for = max(locked_for, lock_for)

    ip_count = login_guard._incr(_req_ip_key(ip), window)
    if ip_count >= max_ip_requests():
        login_guard._set(_lock_ip_key(ip), 1, lock_for)
        locked_for = max(locked_for, lock_for)

    return email_count, ip_count, locked_for


def record_request(email: str, ip: str) -> int:
    """Count a reset request and lock if a threshold is crossed.

    Returns lockout seconds when this request caused a lock. The request
    that reaches the quota is still allowed; later requests see
    ``retry_after``.
    """
    _, _, locked_for = _reserve(email, ip)
    return locked_for


def admit_request(email: str, ip: str) -> int:
    """Reserve a reset-quota slot, or return retry-after seconds.

    Concurrent callers can all observe an unlocked key. Each reservation
    still increments the shared counter, and only the request that uses
    the last remaining slot is admitted. Excess requests receive 429.
    """
    remaining = retry_after(email, ip)
    if remaining:
        return remaining
    email_count, ip_count, _ = _reserve(email, ip)
    over_email = bool(email) and email_count > max_email_requests()
    over_ip = ip_count > max_ip_requests()
    if over_email or over_ip:
        return retry_after(email, ip) or lockout_seconds()
    return 0


def too_many_requests_response(retry_after_seconds: int, api: bool = True):
    return login_guard.too_many_requests_response(
        retry_after_seconds, api, LOCKOUT_MESSAGE
    )
