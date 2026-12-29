# encoding: utf-8
"""Revoke only the session credential presented on logout.

The production-pinned ``ckanext-auth`` ``user_logout`` ignores the caller's
API token, looks the account up by the supplied user ID, and deletes every
``frontend_token`` for that user. A superseded NextAuth cookie can therefore
sign out a newer login. This wrapper requires the presented credential and
revokes that token alone.
"""
from __future__ import annotations

import logging
from typing import Any, Optional

import ckan.plugins.toolkit as toolkit
from ckan.lib.api_token import decode as decode_api_token
from ckan.plugins.toolkit import chained_action

from ckanext.wri.logic.api_token import SESSION_TOKEN_NAMES

log = logging.getLogger(__name__)


def _presented_api_token() -> Optional[str]:
    try:
        header_name = toolkit.config.get("apitoken_header_name") or "Authorization"
        value = toolkit.request.headers.get(header_name)
    except Exception:
        return None
    if not value:
        return None
    return str(value)


def _token_jti(encoded: str) -> Optional[str]:
    try:
        payload = decode_api_token(encoded)
    except Exception:
        log.debug("Could not decode logout API token", exc_info=True)
        return None
    if not payload:
        return None
    jti = payload.get("jti")
    return str(jti) if jti else None


def _authenticated_user(context: dict[str, Any]) -> str:
    toolkit.check_access("user_logout", context, {})
    user = context.get("user")
    if not user:
        raise toolkit.NotAuthorized("Have to be logged in")
    return user


@chained_action
def user_logout(next_func, context, data_dict):
    """Revoke the signing-out session token and leave other credentials alone.

    ``next_func`` is the pinned ``ckanext-auth`` logout, which revokes every
    ``frontend_token`` for the supplied user ID. This replacement never calls
    it. The user ID in ``data_dict`` is ignored so a replayed cookie cannot
    name the account and wipe a replacement session.
    """
    user = _authenticated_user(context)
    encoded = _presented_api_token()
    jti = _token_jti(encoded) if encoded else None
    if jti:
        token_obj = context["model"].ApiToken.get(jti)
        if token_obj is not None:
            owner = token_obj.owner
            if owner is None or owner.name != user:
                raise toolkit.NotAuthorized("Have to be logged in")
            if token_obj.name in SESSION_TOKEN_NAMES:
                toolkit.get_action("api_token_revoke")(
                    {"ignore_auth": True, "user": user, "model": context["model"]},
                    {"jti": jti},
                )

    return toolkit.get_action("user_show")(
        {"ignore_auth": True, "user": user, "model": context["model"]},
        {"id": user},
    )
