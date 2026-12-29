import pytest
from ckan.lib.api_token import get_user_from_token
from ckan.logic import get_action
from ckan.model import Session
import ckan.model as model
import ckan.plugins as plugins
import ckan.tests.factories as factories

from ckanext.wri.logic.totp import totp
from ckanext.wri.logic.user_login import user_login


def _complete_mfa_login(user, password):
    setup = user_login(
        lambda context, data_dict: {"name": user["name"]},
        _context(),
        {"id": user["name"], "password": password},
    )
    secret = setup.get("mfa_secret")
    if secret:
        user_login(
            lambda context, data_dict: {"name": user["name"]},
            _context(),
            {"id": user["name"], "password": password, "totp": totp(secret)},
        )
        return secret
    user_obj = model.User.get(user["name"])
    extras = (user_obj.plugin_extras or {}).get("wri_mfa") or {}
    return extras.get("secret")


def _context():
    return {"model": model, "session": Session}


@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_wrong_password_does_not_call_original_login():
    password = "correct-horse-battery"
    user = factories.User(password=password)
    called = []

    def next_func(context, data_dict):
        called.append(data_dict)
        return {"name": user["name"]}

    result = user_login(
        next_func,
        _context(),
        {"id": user["name"], "password": "wrong-password"},
    )

    assert called == []
    assert "errors" in result
    assert result["errors"]["auth"]


@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_wrong_password_by_email_does_not_call_original_login():
    password = "correct-horse-battery"
    user = factories.User(password=password)
    called = []

    def next_func(context, data_dict):
        called.append(data_dict)
        return {"name": user["name"]}

    result = user_login(
        next_func,
        _context(),
        {"id": user["email"], "password": "wrong-password"},
    )

    assert called == []
    assert "errors" in result


@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_correct_password_calls_original_login():
    password = "correct-horse-battery"
    user = factories.User(password=password)
    called = []

    def next_func(context, data_dict):
        called.append(data_dict)
        return {"name": user["name"], "frontend_token": "minted"}

    secret = _complete_mfa_login(user, password)
    result = user_login(
        next_func,
        _context(),
        {"id": user["name"], "password": password, "totp": totp(secret)},
    )

    assert called == [
        {"id": user["name"], "password": password, "totp": totp(secret)}
    ]
    assert result["frontend_token"] == "minted"


@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_unknown_user_still_calls_original_login():
    called = []

    def next_func(context, data_dict):
        called.append(data_dict)
        return {"errors": {"auth": ["Username or password entered was incorrect"]}}

    data_dict = {"id": "missing-user", "password": "whatever"}
    user_login(next_func, _context(), data_dict)

    assert called == [data_dict]


@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_sso_login_skips_password_precheck():
    called = []

    def next_func(context, data_dict):
        called.append(data_dict)
        return {"name": "sso-user"}

    data_dict = {"from_azure": True, "id_token": "jwt"}
    result = user_login(next_func, _context(), data_dict)

    assert called == [data_dict]
    assert result["name"] == "sso-user"


@pytest.mark.ckan_config("ckanext.auth.include_frontend_login_token", True)
@pytest.mark.usefixtures("with_plugins")
def test_failed_password_login_keeps_existing_frontend_token(test_request_context):
    if not plugins.plugin_loaded("auth"):
        pytest.skip("ckanext-auth is not loaded")

    password = "correct-horse-battery"
    with test_request_context():
        user = factories.User(password=password)
        created = get_action("api_token_create")(
            {"ignore_auth": True, "user": user["name"]},
            {"user": user["name"], "name": "frontend_token"},
        )
        token = created["token"]
        owner = get_user_from_token(token, update_access_time=False)
        assert owner is not None
        assert owner.name == user["name"]

        failed = get_action("user_login")(
            {}, {"id": user["name"], "password": "wrong-password"}
        )
        assert "errors" in failed

        owner = get_user_from_token(token, update_access_time=False)
        assert owner is not None
        assert owner.name == user["name"]


@pytest.mark.usefixtures("with_plugins")
def test_non_string_credentials_return_the_generic_error(test_request_context):
    if not plugins.plugin_loaded("auth"):
        pytest.skip("ckanext-auth is not loaded")

    with test_request_context():
        for data_dict in (
            {"id": 42, "password": "wrong"},
            {"id": ["alice"], "password": "wrong"},
            {"id": "alice", "password": ["wrong"]},
        ):
            result = get_action("user_login")({}, data_dict)
            assert "errors" in result


@pytest.mark.ckan_config("ckanext.auth.include_frontend_login_token", True)
@pytest.mark.usefixtures("with_plugins")
def test_successful_password_login_rotates_frontend_token(test_request_context):
    if not plugins.plugin_loaded("auth"):
        pytest.skip("ckanext-auth is not loaded")

    password = "correct-horse-battery"
    with test_request_context():
        user = factories.User(password=password)
        setup = get_action("user_login")(
            {}, {"id": user["name"], "password": password}
        )
        secret = setup["mfa_secret"]
        first = get_action("user_login")(
            {},
            {
                "id": user["name"],
                "password": password,
                "totp": totp(secret),
            },
        )
        first_token = first.get("frontend_token")
        assert first_token

        second = get_action("user_login")(
            {},
            {
                "id": user["name"],
                "password": password,
                "totp": totp(secret),
            },
        )
        second_token = second.get("frontend_token")
        assert second_token
        assert second_token != first_token
        assert get_user_from_token(first_token, update_access_time=False) is None
        owner = get_user_from_token(second_token, update_access_time=False)
        assert owner is not None
        assert owner.name == user["name"]
