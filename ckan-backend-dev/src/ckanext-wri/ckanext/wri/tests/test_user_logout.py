import pytest
from ckan.lib.api_token import get_user_from_token
from ckan.logic import NotAuthorized, get_action
import ckan.model as model
import ckan.plugins as plugins
import ckan.tests.factories as factories

from ckanext.wri.logic.api_token import revoke_tokens_named
from ckanext.wri.logic.totp import totp


def _mint_frontend_token(user):
    created = get_action("api_token_create")(
        {"ignore_auth": True, "user": user["name"]},
        {"user": user["name"], "name": "frontend_token"},
    )
    return created["token"]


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
    assert result["sysadmin"] is False


@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_user_session_validate_rejects_inactive_user():
    user = factories.User()
    user_obj = model.User.get(user["id"])
    user_obj.state = "pending"
    model.Session.commit()

    with pytest.raises(NotAuthorized):
        get_action("user_session_validate")({"user": user["name"]}, {})


@pytest.mark.usefixtures("with_plugins")
def test_user_session_validate_http_rejects_deleted_user(app):
    user = factories.Sysadmin()
    token = _mint_frontend_token(user)
    get_action("user_delete")({"ignore_auth": True}, {"id": user["id"]})

    response = app.post(
        "/api/3/action/user_session_validate",
        headers={"Authorization": token},
    )
    assert response.status_code == 403
    assert response.json["success"] is False


@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_user_session_validate_reports_current_sysadmin_flag():
    user = factories.Sysadmin()
    context = {"user": user["name"]}
    result = get_action("user_session_validate")(context, {})
    assert result["sysadmin"] is True

    get_action("user_update")(
        {"ignore_auth": True, "user": user["name"]},
        {
            "id": user["id"],
            "email": user["email"],
            "sysadmin": False,
        },
    )

    demoted = get_action("user_session_validate")(context, {})
    assert demoted["sysadmin"] is False


@pytest.mark.ckan_config("ckanext.auth.include_frontend_login_token", True)
@pytest.mark.usefixtures("with_plugins")
def test_logout_with_superseded_token_keeps_newer_session(test_request_context):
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
        second = get_action("user_login")(
            {},
            {
                "id": user["name"],
                "password": password,
                "totp": totp(secret),
            },
        )
        second_token = second.get("frontend_token")
        assert first_token and second_token
        assert first_token != second_token

    with test_request_context(headers={"Authorization": first_token}):
        with pytest.raises(NotAuthorized):
            get_action("user_logout")({}, {"id": user["id"]})
        get_action("user_logout")(
            {"user": user["name"]}, {"id": user["id"]}
        )

    owner = get_user_from_token(second_token, update_access_time=False)
    assert owner is not None
    assert owner.name == user["name"]


@pytest.mark.ckan_config("ckanext.auth.include_frontend_login_token", True)
@pytest.mark.usefixtures("with_plugins")
def test_logout_revokes_only_the_presented_session_token(test_request_context):
    if not plugins.plugin_loaded("auth"):
        pytest.skip("ckanext-auth is not loaded")

    with test_request_context():
        user = factories.User()
        session_token = _mint_frontend_token(user)
        other = get_action("api_token_create")(
            {"ignore_auth": True, "user": user["name"]},
            {"user": user["name"], "name": "datapusher"},
        )
        other_token = other["token"]

    with test_request_context(headers={"Authorization": session_token}):
        get_action("user_logout")(
            {"user": user["name"]}, {"id": user["id"]}
        )

    assert get_user_from_token(session_token, update_access_time=False) is None
    other_owner = get_user_from_token(other_token, update_access_time=False)
    assert other_owner is not None
    assert other_owner.name == user["name"]


@pytest.mark.ckan_config("ckanext.auth.include_frontend_login_token", True)
@pytest.mark.usefixtures("with_plugins")
def test_logout_without_credential_does_not_revoke_session(test_request_context):
    if not plugins.plugin_loaded("auth"):
        pytest.skip("ckanext-auth is not loaded")

    with test_request_context():
        user = factories.User()
        token = _mint_frontend_token(user)

        with pytest.raises(NotAuthorized):
            get_action("user_logout")({}, {"id": user["id"]})

        owner = get_user_from_token(token, update_access_time=False)
        assert owner is not None
        assert owner.name == user["name"]


@pytest.mark.ckan_config("ckanext.auth.include_frontend_login_token", True)
@pytest.mark.usefixtures("with_plugins")
def test_logout_with_another_users_token_keeps_victim_session(
    test_request_context,
):
    if not plugins.plugin_loaded("auth"):
        pytest.skip("ckanext-auth is not loaded")

    with test_request_context():
        victim = factories.User()
        attacker = factories.User()
        victim_token = _mint_frontend_token(victim)
        attacker_token = _mint_frontend_token(attacker)

    with test_request_context(headers={"Authorization": attacker_token}):
        get_action("user_logout")(
            {"user": attacker["name"]}, {"id": victim["id"]}
        )

    victim_owner = get_user_from_token(victim_token, update_access_time=False)
    assert victim_owner is not None
    assert victim_owner.name == victim["name"]
    assert get_user_from_token(attacker_token, update_access_time=False) is None
