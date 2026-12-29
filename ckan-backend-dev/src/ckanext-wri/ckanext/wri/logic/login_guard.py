# encoding: utf-8
"""Login rate limiting and lockout for AUTH-02.

Password guessing against ``user_login`` and ``/user/login`` was bounded only
by the ingress request ceiling. This module counts failures per account and
per client IP, delays repeated failures, and returns a lockout once the
threshold is crossed.
"""
from __future__ import annotations

import ipaddress
import json
import logging
import re
import threading
import time
from typing import Any, Optional

import ckan.plugins.toolkit as toolkit
from flask import Response

log = logging.getLogger(__name__)

DEFAULT_MAX_ACCOUNT_FAILURES = 5
DEFAULT_MAX_IP_FAILURES = 25
DEFAULT_WINDOW_SECONDS = 15 * 60
DEFAULT_LOCKOUT_SECONDS = 15 * 60
DEFAULT_DELAY_AFTER = 3
DEFAULT_DELAY_STEP_SECONDS = 0.4
DEFAULT_DELAY_CAP_SECONDS = 2.0

_MEMORY: dict[str, tuple[int, float]] = {}
_MEMORY_LOCK = threading.RLock()
_MEMORY_MAX_KEYS = 4096
_MEMORY_SWEEP_EVERY = 64
_memory_ops = 0
_REDIS_TIMEOUT_SECONDS = 2
_REDIS_RETRY_SECONDS = 5
_guard_redis_client: Any = None
_guard_redis_retry_at = 0.0


def _config_int(key: str, default: int) -> int:
    raw = toolkit.config.get(key, default)
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return default
    return value if value > 0 else default


def max_account_failures() -> int:
    return _config_int(
        "ckanext.wri.login.max_account_failures", DEFAULT_MAX_ACCOUNT_FAILURES
    )


def max_ip_failures() -> int:
    return _config_int(
        "ckanext.wri.login.max_ip_failures", DEFAULT_MAX_IP_FAILURES
    )


def window_seconds() -> int:
    return _config_int(
        "ckanext.wri.login.window_seconds", DEFAULT_WINDOW_SECONDS
    )


def lockout_seconds() -> int:
    return _config_int(
        "ckanext.wri.login.lockout_seconds", DEFAULT_LOCKOUT_SECONDS
    )


def normalize_account(value: Any) -> str:
    return value.strip().lower() if isinstance(value, str) else ""


def _parse_ip(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    try:
        return str(ipaddress.ip_address(value.strip()))
    except ValueError:
        return None


def _is_trusted_proxy(addr: Optional[str]) -> bool:
    parsed = _parse_ip(addr)
    if not parsed:
        return False
    ip = ipaddress.ip_address(parsed)
    return bool(ip.is_private or ip.is_loopback or ip.is_link_local)


def client_ip(request) -> str:
    """Return the caller IP, trusting X-Forwarded-For only from a proxy hop."""
    remote = _parse_ip(getattr(request, "remote_addr", None)) or "unknown"
    if not _is_trusted_proxy(remote):
        return remote
    forwarded = request.headers.get("X-Forwarded-For", "")
    if forwarded:
        candidate = _parse_ip(forwarded.split(",")[0])
        if candidate:
            return candidate
    return remote


def _redis():
    """Return a Redis client with finite connect and read deadlines.

    CKAN's helper pings through a pool that has no socket timeouts. A Redis
    host that accepts the connection and then stops responding would stall
    login and password-reset workers instead of using the memory fallback.
    """
    global _guard_redis_client
    if time.time() < _guard_redis_retry_at:
        return None
    if _guard_redis_client is not None:
        return _guard_redis_client
    try:
        from redis import Redis

        url = toolkit.config.get("ckan.redis.url")
        if not url:
            return None
        _guard_redis_client = Redis.from_url(
            url,
            socket_connect_timeout=_REDIS_TIMEOUT_SECONDS,
            socket_timeout=_REDIS_TIMEOUT_SECONDS,
        )
        return _guard_redis_client
    except Exception:
        log.debug("Redis unavailable for login guard", exc_info=True)
        return None


def _mark_redis_unavailable() -> None:
    global _guard_redis_retry_at
    _guard_redis_retry_at = time.time() + _REDIS_RETRY_SECONDS


def _memory_purge_expired(now: Optional[float] = None) -> None:
    ts = time.time() if now is None else now
    expired = [key for key, (_, expires) in _MEMORY.items() if expires <= ts]
    for key in expired:
        _MEMORY.pop(key, None)


def _memory_enforce_limit() -> None:
    if len(_MEMORY) <= _MEMORY_MAX_KEYS:
        return
    _memory_purge_expired()
    overflow = len(_MEMORY) - _MEMORY_MAX_KEYS
    if overflow <= 0:
        return
    oldest = sorted(_MEMORY.items(), key=lambda item: item[1][1])[:overflow]
    for key, _ in oldest:
        _MEMORY.pop(key, None)


def _memory_maybe_sweep() -> None:
    global _memory_ops
    _memory_ops += 1
    if _memory_ops % _MEMORY_SWEEP_EVERY == 0:
        _memory_purge_expired()
        _memory_enforce_limit()


def _memory_get(key: str) -> int:
    with _MEMORY_LOCK:
        item = _MEMORY.get(key)
        if not item:
            return 0
        value, expires = item
        if expires <= time.time():
            _MEMORY.pop(key, None)
            return 0
        return value


def _memory_set(key: str, value: int, ttl: int) -> None:
    with _MEMORY_LOCK:
        _MEMORY[key] = (value, time.time() + ttl)
        _memory_maybe_sweep()
        _memory_enforce_limit()


def _memory_ttl(key: str) -> int:
    with _MEMORY_LOCK:
        item = _MEMORY.get(key)
        if not item:
            return 0
        _, expires = item
        remaining = int(expires - time.time())
        if remaining <= 0:
            _MEMORY.pop(key, None)
            return 0
        return remaining


def _memory_delete(*keys: str) -> None:
    with _MEMORY_LOCK:
        for key in keys:
            _MEMORY.pop(key, None)


def _memory_incr(key: str, ttl: int) -> int:
    with _MEMORY_LOCK:
        current = _memory_get(key)
        value = current + 1
        remaining = _memory_ttl(key) if current else ttl
        _memory_set(key, value, remaining or ttl)
        return value


def _redis_command(command, fallback):
    """Run a Redis command, falling back to memory if the client fails.

    Connection and command errors, including socket timeouts, must not
    escape into the login or password-reset request hook. Writes also
    update memory so a later fallback still has the last known count if
    Redis applied the write and then dropped the connection.
    """
    redis = _redis()
    if redis is None:
        return fallback()
    try:
        return command(redis)
    except Exception:
        _mark_redis_unavailable()
        log.warning(
            "Login guard Redis command failed; using in-process fallback",
            exc_info=True,
        )
        return fallback()


def _get(key: str) -> int:
    def command(redis):
        raw = redis.get(key)
        if raw is None:
            return 0
        try:
            value = int(raw)
        except (TypeError, ValueError):
            return 0
        remaining = _memory_ttl(key)
        if value and remaining:
            _memory_set(key, value, remaining)
        return value

    return _redis_command(command, lambda: _memory_get(key))


def _incr(key: str, ttl: int) -> int:
    def command(redis):
        value = int(redis.incr(key))
        remaining = ttl
        if value == 1:
            redis.expire(key, ttl)
        else:
            redis_ttl = int(redis.ttl(key))
            if redis_ttl > 0:
                remaining = redis_ttl
        _memory_set(key, value, remaining)
        return value

    return _redis_command(command, lambda: _memory_incr(key, ttl))


def _set(key: str, value: int, ttl: int) -> None:
    def command(redis):
        redis.setex(key, ttl, value)
        _memory_set(key, value, ttl)

    def fallback():
        _memory_set(key, value, ttl)

    _redis_command(command, fallback)


def _ttl(key: str) -> int:
    def command(redis):
        remaining = int(redis.ttl(key))
        if remaining > 0:
            value = _memory_get(key) or 1
            _memory_set(key, value, remaining)
            return remaining
        _memory_delete(key)
        return 0

    return _redis_command(command, lambda: _memory_ttl(key))


def _delete(*keys: str) -> None:
    def command(redis):
        redis.delete(*keys)
        _memory_delete(*keys)

    _redis_command(command, lambda: _memory_delete(*keys))


def _fail_account_key(account: str) -> str:
    return f"wri:login:fail:acct:{account}"


def _fail_ip_key(ip: str) -> str:
    return f"wri:login:fail:ip:{ip}"


def _lock_account_key(account: str) -> str:
    return f"wri:login:lock:acct:{account}"


def _lock_ip_key(ip: str) -> str:
    return f"wri:login:lock:ip:{ip}"


def lock_retry_after(account: str, ip: str) -> int:
    """Seconds until the caller may try again, or 0 if not locked."""
    remaining = 0
    if account:
        remaining = max(remaining, _ttl(_lock_account_key(account)))
    remaining = max(remaining, _ttl(_lock_ip_key(ip)))
    return remaining


def failure_delay_seconds(account: str, ip: str) -> float:
    failures = 0
    if account:
        failures = max(failures, _get(_fail_account_key(account)))
    failures = max(failures, _get(_fail_ip_key(ip)))
    if failures < DEFAULT_DELAY_AFTER:
        return 0.0
    delay = (failures - DEFAULT_DELAY_AFTER + 1) * DEFAULT_DELAY_STEP_SECONDS
    return min(delay, DEFAULT_DELAY_CAP_SECONDS)


def record_failure(account: str, ip: str) -> int:
    """Count a failed login and lock if a threshold is crossed.

    Returns retry-after seconds when this failure caused a lockout.
    """
    window = window_seconds()
    lock_for = lockout_seconds()
    locked_for = 0

    if account:
        acct_fails = _incr(_fail_account_key(account), window)
        if acct_fails >= max_account_failures():
            _set(_lock_account_key(account), 1, lock_for)
            locked_for = max(locked_for, lock_for)

    ip_fails = _incr(_fail_ip_key(ip), window)
    if ip_fails >= max_ip_failures():
        _set(_lock_ip_key(ip), 1, lock_for)
        locked_for = max(locked_for, lock_for)

    return locked_for


def record_success(account: str) -> None:
    if not account:
        return
    _delete(_fail_account_key(account), _lock_account_key(account))


# CKAN core serves /api/action and /api/3/action. The WRI API blueprint also
# registers /api/1, /api/2, and /3 aliases for the same Action API. Werkzeug's
# int converter accepts leading zeros, so /api/03/action reaches it as well.
_ACTION_API_PATH = re.compile(r"(?:/api|/api/\d+|/\d+)/action/([^/]+)$")


def is_action_api_path(path: str, action: str) -> bool:
    match = _ACTION_API_PATH.search(path.rstrip("/"))
    return match is not None and match.group(1) == action


def is_login_api_path(path: str) -> bool:
    return is_action_api_path(path, "user_login")


def is_login_web_path(path: str) -> bool:
    normalized = path.rstrip("/")
    return normalized.endswith("/user/login") or normalized.endswith(
        "/login_generic"
    )


def _request_form(request) -> Any:
    return getattr(request, "form", None) or {}


def json_form_payload(form) -> dict[str, Any]:
    """Decode CKAN's JSON-encoded form body.

    CKAN 2.11 accepts a single form key whose value is ``1`` or empty and
    treats that key as a JSON object. Rate limiting has to read the same
    payload the login and password-reset actions receive.
    """
    if not form or len(form) != 1:
        return {}
    encoded, marker = next(iter(form.items()))
    if marker not in ("1", ""):
        return {}
    try:
        parsed = json.loads(encoded)
    except (TypeError, ValueError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _submitted_account(request) -> str:
    form = _request_form(request)
    if is_login_api_path(request.path):
        payload: dict[str, Any] = {}
        if request.is_json:
            parsed = request.get_json(silent=True) or {}
            payload = parsed if isinstance(parsed, dict) else {}
        elif request.data:
            try:
                parsed = json.loads(request.data.decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                parsed = {}
            payload = parsed if isinstance(parsed, dict) else {}
        if not payload:
            payload = json_form_payload(form)
        return normalize_account(
            payload.get("id")
            or payload.get("login")
            or payload.get("email")
            or form.get("id")
            or form.get("login")
            or form.get("email")
        )
    return normalize_account(form.get("login") or form.get("id"))


def canonical_account(identifier: str) -> str:
    """Map a username, user ID, or email to one key per user.

    Login accepts a username or an email, so keying limits on the submitted
    value would give one account a separate bucket for each. Unknown
    identifiers keep their normalized value.
    """
    identifier = normalize_account(identifier)
    if not identifier:
        return ""
    try:
        from sqlalchemy import func

        from ckan import model

        user = model.User.get(identifier)
        if user is None:
            user = (
                model.Session.query(model.User)
                .filter(func.lower(model.User.email) == identifier)
                .first()
            )
        return user.id if user is not None else identifier
    except Exception:
        log.debug("Could not resolve login identifier", exc_info=True)
        return identifier


def account_from_request(request) -> str:
    return canonical_account(_submitted_account(request))


def _api_payload(request) -> dict[str, Any]:
    form = _request_form(request)
    payload: Any = {}
    if request.is_json:
        payload = request.get_json(silent=True) or {}
    elif request.data:
        try:
            payload = json.loads(request.data.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            payload = {}
    if not payload:
        payload = json_form_payload(form)
    return payload if isinstance(payload, dict) else {}


def is_sso_login_request(request) -> bool:
    """SSO logins authenticate the identity in the token, not the submitted id."""
    if not is_login_api_path(request.path):
        return False
    payload = _api_payload(request)
    form = _request_form(request)
    return any(
        payload.get(flag) or form.get(flag) for flag in ("from_azure", "from_okta")
    )


def authenticated_account(response) -> str:
    """Canonical key of the user a successful API login returned."""
    payload = response.get_json(silent=True) or {}
    result = payload.get("result") if isinstance(payload, dict) else None
    if not isinstance(result, dict):
        return ""
    user_id = result.get("id")
    return canonical_account(user_id) if isinstance(user_id, str) else ""


def login_failed(request, response) -> bool:
    if is_login_api_path(request.path):
        if response.status_code == 429:
            return False
        payload = response.get_json(silent=True) or {}
        result = payload.get("result") if isinstance(payload, dict) else None
        if isinstance(result, dict) and (
            result.get("mfa_required") or result.get("mfa_setup_required")
        ):
            return False
        if isinstance(result, dict) and result.get("errors"):
            return True
        if isinstance(payload, dict) and payload.get("success") is False:
            return True
        return response.status_code >= 400
    if is_login_web_path(request.path):
        return response.status_code not in (301, 302, 303, 307, 308)
    return False


def login_succeeded(request, response) -> bool:
    if is_login_api_path(request.path):
        if response.status_code != 200:
            return False
        payload = response.get_json(silent=True) or {}
        result = payload.get("result") if isinstance(payload, dict) else None
        return isinstance(result, dict) and bool(result.get("id")) and not result.get(
            "errors"
        )
    if is_login_web_path(request.path):
        return response.status_code in (301, 302, 303, 307, 308)
    return False


def too_many_requests_response(
    retry_after: int, api: bool, message: Optional[str] = None
):
    headers = {"Retry-After": str(max(retry_after, 1))}
    message = message or "Too many login attempts. Try again later."
    if api:
        body = json.dumps(
            {
                "success": False,
                "error": {
                    "__type": "Too Many Requests",
                    "message": message,
                },
            }
        )
        return Response(
            body, status=429, headers=headers, content_type="application/json"
        )
    return Response(message, status=429, headers=headers)
