# encoding: utf-8
"""Authenticate password logins before ckanext-auth rotates session tokens.

The production-pinned ``ckanext-auth`` ``user_login`` mints a new
``frontend_token`` before checking the password. ``generate_token`` revokes
every existing ``frontend_token`` first, so one wrong password signs the
legitimate user out on the next session check.
"""
from __future__ import annotations

from typing import Any

from ckan.common import _
from ckan.plugins.toolkit import chained_action

from ckanext.wri.logic.user_mfa import enforce_password_mfa


def _generic_error() -> dict[str, Any]:
    return {
        "errors": {"auth": [_("Username or password entered was incorrect")]},
        "error_summary": {_("auth"): _("Incorrect username or password")},
    }


def _password_login_user(context: dict[str, Any], login_id: str):
    model = context["model"]
    session = context["session"]
    if "@" in login_id:
        return (
            session.query(model.User)
            .filter(model.User.email == login_id)
            .first()
        )
    return model.User.get(login_id)


def _password_is_valid(user_obj: Any, password: str) -> bool:
    # Check the password on the user row. CKAN's default_authenticate also
    # reads request/recaptcha state, which is not always present on the
    # Action API path that NextAuth uses.
    if not user_obj.is_active:
        return False
    try:
        return bool(user_obj.validate_password(password))
    except Exception:
        return False


@chained_action
def user_login(next_func, context, data_dict):
    """Reject a bad password before the original login action runs.

    SSO logins already validate the identity token before minting a
    ``frontend_token``, so those requests pass through unchanged. Unknown
    users and missing credentials also pass through: the original action
    returns the generic error without rotating tokens.
    """
    if data_dict.get("from_azure") or data_dict.get("from_okta"):
        return next_func(context, data_dict)

    login_id = data_dict.get("id")
    password = data_dict.get("password")
    if login_id is not None and not isinstance(login_id, str):
        return _generic_error()
    if password is not None and not isinstance(password, str):
        return _generic_error()
    if not login_id or not password:
        return next_func(context, data_dict)

    user_obj = _password_login_user(context, login_id)
    if user_obj is None:
        return next_func(context, data_dict)

    if not _password_is_valid(user_obj, password):
        return _generic_error()

    mfa_result = enforce_password_mfa(user_obj, data_dict)
    if mfa_result is not None:
        return mfa_result

    return next_func(context, data_dict)
