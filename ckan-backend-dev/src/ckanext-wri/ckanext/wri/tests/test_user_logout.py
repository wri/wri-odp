import pytest
from ckan.logic import NotAuthorized, get_action
import ckan.tests.factories as factories

from ckanext.wri.logic.api_token import revoke_tokens_named
from ckan.lib.api_token import get_user_from_token


@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_revoke_tokens_named_drops_frontend_token():
    user = factories.User()
    context = {"ignore_auth": True, "user": user["name"]}
    created = get_action("api_token_create")(
        context, {"user": user["name"], "name": "frontend_token"}
    )
    token = created["token"]
    assert get_user_from_token(token, update_access_time=False) is not None

    revoke_tokens_named(context, user["name"], "frontend_token")

    assert get_user_from_token(token, update_access_time=False) is None


@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_user_session_validate_requires_authentication():
    with pytest.raises(NotAuthorized):
        get_action("user_session_validate")({"user": ""}, {})


@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_user_session_validate_accepts_logged_in_user():
    user = factories.User()
    result = get_action("user_session_validate")({"user": user["name"]}, {})
    assert result["name"] == user["name"]
