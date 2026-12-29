# encoding: utf-8
"""API token expiry and rotation for AUTH-01.

CKAN 2.11 mints JWTs with ``jti`` and ``iat`` only. PyJWT then accepts those
tokens forever, and a captured ``Authorization`` header stays valid until
someone revokes the row by hand. This module stamps ``exp`` on every new
token and rejects tokens that are expired. Legacy tokens without ``exp``
remain valid until a synthetic lifetime from ``iat`` elapses.
"""
from __future__ import annotations

import hashlib
import logging
import time
from contextlib import contextmanager
from typing import Any, Iterator, Mapping, Optional

import ckan.logic as logic
import ckan.plugins.toolkit as toolkit
from ckan.lib.api_token import decode as decode_api_token
from ckan.plugins.toolkit import chained_action
from sqlalchemy import text

log = logging.getLogger(__name__)

# Interactive login tokens. Matches the NextAuth session lifetime.
DEFAULT_SESSION_TTL_SECONDS = 12 * 60 * 60
# User-created API tokens from api_token_create.
DEFAULT_API_TTL_SECONDS = 7 * 24 * 60 * 60
# Prefect / datapusher jobs can run for hours.
DEFAULT_SERVICE_TTL_SECONDS = 24 * 60 * 60
# Static admin credentials stored in frontend and Prefect secrets.
DEFAULT_PERSISTENT_TTL_SECONDS = 365 * 24 * 60 * 60

SESSION_TOKEN_NAMES = frozenset({"frontend_token"})
SERVICE_TOKEN_NAMES = frozenset({"datapusher", "datapusher_force"})
PERSISTENT_TOKEN_NAMES = frozenset(
    {
        "frontend-sysadmin",
        "local-dev-token",
        "ckan-api-key",
        "ckan-api-key-dev",
        "ckan-api-key-staging",
        "ckan-api-key-prod",
    }
)
PERSISTENT_TOKEN_PREFIXES = ("frontend-sysadmin-", "ckan-api-key-")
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


def persistent_ttl_seconds() -> int:
    return _config_int(
        "ckanext.wri.api_token.persistent_ttl", DEFAULT_PERSISTENT_TTL_SECONDS
    )


def is_persistent_token_name(name: Optional[str]) -> bool:
    if not name:
        return False
    if name in PERSISTENT_TOKEN_NAMES:
        return True
    return name.startswith(PERSISTENT_TOKEN_PREFIXES)


def ttl_for_name(name: Optional[str]) -> int:
    if name in SESSION_TOKEN_NAMES:
        return session_ttl_seconds()
    if name in SERVICE_TOKEN_NAMES:
        return service_ttl_seconds()
    if is_persistent_token_name(name):
        return persistent_ttl_seconds()
    return api_ttl_seconds()


def legacy_ttl_for_name(name: Optional[str]) -> int:
    """Lifetime for a pre-expiry token, based on its stored name.

    Session and service tokens keep their short lifetimes. Every other
    legacy name, including unrecognized admin or Prefect secrets, uses the
    persistent TTL so deployment does not cut those credentials over at the
    seven-day API default.
    """
    if name in SESSION_TOKEN_NAMES or name in SERVICE_TOKEN_NAMES:
        return ttl_for_name(name)
    return persistent_ttl_seconds()


def _token_name(jti: Optional[str]) -> Optional[str]:
    if not jti:
        return None
    try:
        from ckan.model import ApiToken

        token = ApiToken.get(jti)
    except Exception:
        log.debug("Could not look up API token %s", jti, exc_info=True)
        return None
    return token.name if token is not None else None


def _issued_at(data: Mapping[str, Any]) -> Optional[int]:
    raw = data.get("iat")
    try:
        return int(raw) if raw is not None else None
    except (TypeError, ValueError):
        return None


def _enforce_legacy_expiry(data: Mapping[str, Any]) -> Mapping[str, Any]:
    """Keep pre-expiry tokens usable until a synthetic lifetime elapses.

    Existing SYS_ADMIN and Prefect secrets were minted without ``exp``.
    Rejecting them on deploy would break those consumers, which have no
    renewal path. Apply the stored token name's TTL from ``iat`` instead.
    Unknown names use the persistent TTL so an in-use admin secret is not
    cut over immediately.
    """
    jti = data.get("jti")
    issued_at = _issued_at(data)
    if issued_at is None:
        log.info("Rejecting API token %s with no exp or iat", jti)
        return {}
    name = _token_name(str(jti) if jti else None)
    ttl = legacy_ttl_for_name(name)
    if issued_at + ttl <= int(time.time()):
        log.info("Rejecting legacy API token %s past synthetic expiry", jti)
        return {}
    log.warning(
        "Accepting legacy API token %s without exp; rotate it before synthetic expiry",
        jti,
    )
    return data


def _is_sysadmin_user(user: Optional[str]) -> bool:
    if not user:
        return False
    from ckan.model import User

    user_obj = User.get(user)
    return bool(user_obj is not None and user_obj.sysadmin)


def ttl_for_new_token(name: Optional[str], user: Optional[str]) -> int:
    """Lifetime for a token being minted for ``user``.

    Callers choose the token name, so a persistent name alone must not extend
    the lifetime. Only sysadmin-owned tokens get the persistent TTL.
    """
    if is_persistent_token_name(name) and not _is_sysadmin_user(user):
        return api_ttl_seconds()
    return ttl_for_name(name)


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
    ttl = ttl_for_new_token(data_dict.get("name"), data_dict.get("user"))
    data = dict(data)
    data["exp"] = issued_at_int + ttl
    return data


def enforce_expiry(data: Mapping[str, Any]) -> Mapping[str, Any]:
    """Drop tokens that are expired.

    Returning a mapping without ``jti`` makes CKAN treat the request as
    unauthenticated. Tokens minted before this change have no ``exp``; they
    stay valid until a synthetic lifetime from ``iat`` elapses so operators
    can rotate SYS_ADMIN and Prefect secrets.
    """
    if not data or "jti" not in data:
        return data

    exp = data.get("exp")
    if exp is None:
        return _enforce_legacy_expiry(data)
    try:
        exp = int(exp)
    except (TypeError, ValueError):
        log.info("Rejecting API token %s with invalid exp", data.get("jti"))
        return {}

    if exp <= int(time.time()):
        log.info("Rejecting expired API token %s", data.get("jti"))
        return {}
    return data


def _canonical_user_key(user: str) -> str:
    try:
        from ckan.model import User

        user_obj = User.get(user)
        if user_obj is not None:
            return user_obj.id
    except Exception:
        log.debug("Could not resolve API token lock user %s", user, exc_info=True)
    return user


def _advisory_lock_id(user_key: str) -> int:
    digest = hashlib.sha256(f"wri:api_token:{user_key}".encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big", signed=True)


def _engine(context: Optional[dict[str, Any]] = None):
    if context and context.get("model") is not None:
        return context["model"].Session.get_bind()
    from ckan import model

    return model.Session.get_bind()


@contextmanager
def user_token_lock(
    user: str, context: Optional[dict[str, Any]] = None
) -> Iterator[None]:
    """Serialize session-token create and rotate for one user.

    Core ``api_token_create`` commits before returning, so a transaction
    advisory lock would drop before rotation. Session-level Postgres locks
    belong to a physical connection, not the ORM Session. Keep one checked-out
    connection for both lock and unlock across the create/rotate operation.
    """
    lock_id = _advisory_lock_id(_canonical_user_key(user))
    connection = _engine(context).connect()
    try:
        connection.execute(
            text("SELECT pg_advisory_lock(:lock_id)"), {"lock_id": lock_id}
        )
        yield
    finally:
        try:
            connection.execute(
                text("SELECT pg_advisory_unlock(:lock_id)"), {"lock_id": lock_id}
            )
        except Exception:
            # Session-level locks survive pool return. Drop this connection so
            # a failed unlock cannot leave later checkouts holding the lock.
            connection.invalidate()
            raise
        finally:
            connection.close()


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
    """Create a job token without committing the caller's ORM session.

    Core ``api_token_create`` always calls ``model.Session.commit()``.
    Dataset create and update hooks mint datapusher credentials before that
    parent save commits, so using it here would persist a partial dataset if
    a later hook or default-view step failed.
    """
    from ckan import model
    from ckan.lib import api_token as api_token_lib

    user_obj = model.User.get(user)
    if user_obj is None:
        raise toolkit.ObjectNotFound("User not found")

    session = model.meta.create_local_session()
    try:
        token_obj = model.ApiToken(user_id=user_obj.id, name=name)
        session.add(token_obj)
        session.commit()
        data = {
            "jti": token_obj.id,
            "iat": api_token_lib.into_seconds(token_obj.created_at),
        }
        data = api_token_lib.postprocess(
            data, token_obj.id, {"user": user, "name": name}
        )
        encoded = api_token_lib.encode(data)
        result = api_token_lib.add_extra({"token": encoded})
        return result.get("token")
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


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
    if user_obj is None or not user_obj.is_active:
        raise toolkit.NotAuthorized("Have to be logged in")
    return {"name": user_obj.name, "sysadmin": bool(user_obj.sysadmin)}


@chained_action
def api_token_create(next_func, context, data_dict):
    """Create the token first, then rotate earlier session tokens.

    Core ``api_token_create`` authorizes and validates the request. Revoking
    beforehand would let a denied caller delete another user's credentials.
    Existing tokens stay in place if creation fails. Concurrent session-token
    creates for the same user are serialized so two logins cannot revoke each
    other's newly minted credentials.
    """
    name = data_dict.get("name")
    user = data_dict.get("user") or context.get("user")
    if name in ROTATING_TOKEN_NAMES and user:
        toolkit.check_access("api_token_create", context, data_dict)
        with user_token_lock(user, context):
            created = next_func(context, data_dict)
            keep_jti = _created_token_jti(created)
            if keep_jti:
                revoke_tokens_named(context, user, name, keep_jti=keep_jti)
            return created

    return next_func(context, data_dict)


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
