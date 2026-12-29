# encoding: utf-8
"""Require a TOTP code before a password login can mint a session."""
from __future__ import annotations

from typing import Any, Optional

from ckan.common import _

from ckanext.wri.logic.totp import generate_secret, provisioning_uri, verify_totp

MFA_EXTRAS_KEY = "wri_mfa"


def _extras(user_obj: Any) -> dict[str, Any]:
    extras = user_obj.plugin_extras or {}
    return dict(extras) if isinstance(extras, dict) else {}


def _mfa_state(user_obj: Any) -> dict[str, Any]:
    state = _extras(user_obj).get(MFA_EXTRAS_KEY) or {}
    return dict(state) if isinstance(state, dict) else {}


def _save_mfa_state(user_obj: Any, state: dict[str, Any]) -> None:
    extras = _extras(user_obj)
    extras[MFA_EXTRAS_KEY] = state
    user_obj.plugin_extras = extras
    user_obj.save()
    # SQLAlchemy does not always detect in-place JSON changes.
    from ckan import model

    model.Session.add(user_obj)
    model.Session.commit()


def mfa_enabled(user_obj: Any) -> bool:
    state = _mfa_state(user_obj)
    return bool(state.get("enabled") and state.get("secret"))


def _challenge(kind: str, message: str, **extra: Any) -> dict[str, Any]:
    payload = {
        kind: True,
        "errors": {"mfa": [message]},
        "error_summary": {"auth": message},
    }
    payload.update(extra)
    return payload


def _invalid_code() -> dict[str, Any]:
    return {
        "errors": {"auth": [_("Authentication code was incorrect")]},
        "error_summary": {_("auth"): _("Authentication code was incorrect")},
    }


def enforce_password_mfa(user_obj: Any, data_dict: dict[str, Any]) -> Optional[dict[str, Any]]:
    """Return a challenge or error, or None when login may continue."""
    code = data_dict.get("totp")
    if code is not None and not isinstance(code, str):
        return _invalid_code()

    state = _mfa_state(user_obj)
    secret = state.get("secret") if isinstance(state.get("secret"), str) else ""
    pending = (
        state.get("pending_secret")
        if isinstance(state.get("pending_secret"), str)
        else ""
    )

    if state.get("enabled") and secret:
        if not code:
            return _challenge(
                "mfa_required",
                _("Authentication code required"),
            )
        if not verify_totp(secret, code):
            return _invalid_code()
        return None

    if not pending:
        pending = generate_secret()
        state["pending_secret"] = pending
        state["enabled"] = False
        _save_mfa_state(user_obj, state)

    if not code:
        return _challenge(
            "mfa_setup_required",
            _("Set up an authenticator app to finish signing in"),
            mfa_secret=pending,
            mfa_otpauth_uri=provisioning_uri(pending, user_obj.name),
        )
    if not verify_totp(pending, code):
        return _invalid_code()

    _save_mfa_state(
        user_obj,
        {"enabled": True, "secret": pending},
    )
    return None
