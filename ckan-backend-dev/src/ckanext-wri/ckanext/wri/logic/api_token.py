# encoding: utf-8
"""API token expiry and rotation for AUTH-01.

CKAN 2.11 mints JWTs with ``jti`` and ``iat`` only. PyJWT then accepts those
tokens forever, and a captured ``Authorization`` header stays valid until
someone revokes the row by hand. This module stamps ``exp`` on every new
token and rejects tokens that are expired or that never received an ``exp``.
"""
from __future__ import annotations

import logging
import time
from typing import Any, Mapping, Optional

import ckan.logic as logic
import ckan.plugins.toolkit as toolkit
from ckan.lib.api_token import decode as decode_api_token
from ckan.plugins.toolkit import chained_action

log = logging.getLogger(__name__)

# Interactive login tokens. Matches the NextAuth session lifetime.
DEFAULT_SESSION_TTL_SECONDS = 12 * 60 * 60
# User-created API tokens from api_token_create.
DEFAULT_API_TTL_SECONDS = 7 * 24 * 60 * 60
# Prefect / datapusher jobs can run for hours.
DEFAULT_SERVICE_TTL_SECONDS = 24 * 60 * 60

SESSION_TOKEN_NAMES = frozenset({"frontend_token"})
SERVICE_TOKEN_NAMES = frozenset({"datapusher", "datapusher_force"})
# Session tokens rotate on login. Service tokens stay independent so
# concurrent Prefect jobs keep the credential they were given until expiry.
ROTATING_TOKEN_NAMES = SESSION_TOKEN_NAMES


def _config_int(key: str, default: int) -> int:
    raw = toolkit.config.get(key, default)
    try:
        value = int(raw)
    except (TypeError, ValueError):
        log.warning("Invalid %s=%r; using default %s", key, raw, default)
        return default
    if value <= 0:
        log.warning("Non-positive %s=%r; using default %s", key, raw, default)
        return default
    return value


def session_ttl_seconds() -> int:
    return _config_int(
        "ckanext.wri.api_token.session_ttl", DEFAULT_SESSION_TTL_SECONDS
    )


def api_ttl_seconds() -> int:
    return _config_int("ckanext.wri.api_token.ttl", DEFAULT_API_TTL_SECONDS)


def service_ttl_seconds() -> int:
    return _config_int(
        "ckanext.wri.api_token.service_ttl", DEFAULT_SERVICE_TTL_SECONDS
    )


def ttl_for_name(name: Optional[str]) -> int:
    if name in SESSION_TOKEN_NAMES:
        return session_ttl_seconds()
    if name in SERVICE_TOKEN_NAMES:
        return service_ttl_seconds()
    return api_ttl_seconds()


def stamp_expiry(
    data: dict[str, Any], jti: str, data_dict: dict[str, Any]
) -> dict[str, Any]:
    """Add ``exp`` to the JWT payload CKAN is about to encode."""
    now = int(time.time())
    issued_at = data.get("iat")
    try:
        issued_at_int = int(issued_at) if issued_at is not None else now
    except (TypeError, ValueError):
        issued_at_int = now
    ttl = ttl_for_name(data_dict.get("name"))
    data = dict(data)
    data["exp"] = issued_at_int + ttl
    return data


def enforce_expiry(data: Mapping[str, Any]) -> Mapping[str, Any]:
    """Drop tokens that are expired or that were minted without ``exp``.

    Returning a mapping without ``jti`` makes CKAN treat the request as
    unauthenticated. Tokens minted before this change have no ``exp`` and
    are rejected immediately so a captured credential cannot outlive deploy.
    """
    if not data or "jti" not in data:
        return data

    exp = data.get("exp")
    if exp is None:
        log.info("Rejecting API token %s with no exp claim", data.get("jti"))
        return {}
    try:
        exp = int(exp)
    except (TypeError, ValueError):
        log.info("Rejecting API token %s with invalid exp", data.get("jti"))
        return {}

    if exp <= int(time.time()):
        log.info("Rejecting expired API token %s", data.get("jti"))
        return {}
    return data


def revoke_tokens_named(
    context: dict[str, Any],
    user: str,
    name: str,
    keep_jti: Optional[str] = None,
) -> None:
    """Revoke existing tokens with this name for ``user``.

    ``keep_jti`` is left in place so a newly minted token stays valid.
    """
    list_context = dict(context)
    list_context["ignore_auth"] = True
    try:
        tokens = toolkit.get_action("api_token_list")(
            list_context, {"user_id": user}
        )
    except Exception:
        log.exception("Could not list API tokens for %s", user)
        return

    for token in tokens or []:
        if token.get("name") != name:
            continue
        jti = token.get("id")
        if not jti or jti == keep_jti:
            continue
        try:
            toolkit.get_action("api_token_revoke")(list_context, {"jti": jti})
        except Exception:
            log.exception("Could not revoke API token %s", jti)


def mint_rotated_token(
    context: Optional[dict[str, Any]], user: str, name: str
) -> Optional[str]:
    """Create a fresh token. Session names also revoke earlier tokens."""
    ctx = dict(context or {})
    ctx["ignore_auth"] = True
    created = toolkit.get_action("api_token_create")(
        ctx, {"user": user, "name": name}
    )
    return created.get("token") if created else None


@logic.side_effect_free
def user_session_validate(
    context: dict[str, Any], data_dict: dict[str, Any]
) -> dict[str, Any]:
    """Return the current user and sysadmin flag for a still-valid token."""
    toolkit.check_access("user_session_validate", context, data_dict)
    user = context.get("user")
    if not user:
        raise toolkit.NotAuthorized("Have to be logged in")
    user_obj = context["model"].User.get(user)
    if user_obj is None:
        raise toolkit.NotAuthorized("Have to be logged in")
    return {"name": user_obj.name, "sysadmin": bool(user_obj.sysadmin)}


@chained_action
def api_token_create(next_func, context, data_dict):
    """Create the token first, then rotate earlier session tokens.

    Core ``api_token_create`` authorizes and validates the request. Revoking
    beforehand would let a denied caller delete another user's credentials.
    Existing tokens stay in place if creation fails.
    """
    created = next_func(context, data_dict)
    name = data_dict.get("name")
    user = data_dict.get("user") or context.get("user")
    keep_jti = _created_token_jti(created)
    if name in ROTATING_TOKEN_NAMES and user and keep_jti:
        revoke_tokens_named(context, user, name, keep_jti=keep_jti)
    return created


def _created_token_jti(created: Optional[dict[str, Any]]) -> Optional[str]:
    """Return the jti of a newly minted token.

    CKAN 2.11 returns only the encoded ``token``. The jti is recovered from
    that value so rotation can keep the new credential and revoke the rest.
    """
    if not created:
        return None
    jti = created.get("id")
    if jti:
        return jti
    encoded = created.get("token")
    if not encoded:
        return None
    try:
        payload = decode_api_token(encoded)
    except Exception:
        log.exception("Could not decode newly created API token")
        return None
    if not payload:
        return None
    return payload.get("jti")
