import time

import jwt
import pytest
from ckan.lib.api_token import get_user_from_token
from ckan.logic import NotAuthorized, ValidationError, get_action
from ckan.model import ApiToken, User
import ckan.tests.factories as factories

from ckanext.wri.logic import api_token as api_token_logic


def test_ttl_for_name_uses_session_service_and_default():
    assert api_token_logic.ttl_for_name("frontend_token") == (
        api_token_logic.DEFAULT_SESSION_TTL_SECONDS
    )
    assert api_token_logic.ttl_for_name("datapusher") == (
        api_token_logic.DEFAULT_SERVICE_TTL_SECONDS
    )
    assert api_token_logic.ttl_for_name("my-script") == (
        api_token_logic.DEFAULT_API_TTL_SECONDS
    )


def test_stamp_expiry_adds_exp_from_iat():
    issued_at = 1_700_000_000
    stamped = api_token_logic.stamp_expiry(
        {"jti": "abc", "iat": issued_at},
        "abc",
        {"name": "frontend_token", "user": "alice"},
    )
    assert stamped["exp"] == issued_at + api_token_logic.DEFAULT_SESSION_TTL_SECONDS
    assert stamped["jti"] == "abc"


def test_enforce_expiry_rejects_missing_exp():
    assert api_token_logic.enforce_expiry({"jti": "abc", "iat": int(time.time())}) == {}


def test_enforce_expiry_rejects_expired_token():
    assert (
        api_token_logic.enforce_expiry(
            {"jti": "abc", "iat": 1, "exp": int(time.time()) - 10}
        )
        == {}
    )


def test_enforce_expiry_accepts_unexpired_token():
    payload = {"jti": "abc", "iat": int(time.time()), "exp": int(time.time()) + 60}
    assert api_token_logic.enforce_expiry(payload) == payload


@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_api_token_create_stamps_exp_and_authenticates():
    user = factories.User()
    created = get_action("api_token_create")(
        {"ignore_auth": True, "user": user["name"]},
        {"user": user["name"], "name": "integration-token"},
    )
    claims = jwt.decode(created["token"], options={"verify_signature": False})
    assert "exp" in claims
    assert claims["exp"] > claims["iat"]
    owner = get_user_from_token(created["token"], update_access_time=False)
    assert owner is not None
    assert owner.name == user["name"]


@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_token_without_exp_is_rejected():
    user = factories.User()
    token_obj = ApiToken(user_id=User.get(user["name"]).id, name="legacy")
    token_obj.save()
    encoded = jwt.encode(
        {"jti": token_obj.id, "iat": int(time.time())},
        "wri-test-api-token-secret-32bytes",
        algorithm="HS256",
    )
    if isinstance(encoded, bytes):
        encoded = encoded.decode("utf-8")
    assert get_user_from_token(encoded, update_access_time=False) is None


@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_frontend_token_is_rotated_on_create():
    user = factories.User()
    context = {"ignore_auth": True, "user": user["name"]}
    first = get_action("api_token_create")(
        context, {"user": user["name"], "name": "frontend_token"}
    )
    second = get_action("api_token_create")(
        context, {"user": user["name"], "name": "frontend_token"}
    )
    tokens = get_action("api_token_list")(context, {"user_id": user["name"]})
    frontend = [token for token in tokens if token["name"] == "frontend_token"]
    assert len(frontend) == 1
    assert get_user_from_token(first["token"], update_access_time=False) is None
    owner = get_user_from_token(second["token"], update_access_time=False)
    assert owner is not None
    assert owner.name == user["name"]


@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_datapusher_token_is_not_rotated_on_create():
    user = factories.User()
    context = {"ignore_auth": True, "user": user["name"]}
    first = get_action("api_token_create")(
        context, {"user": user["name"], "name": "datapusher"}
    )
    second = get_action("api_token_create")(
        context, {"user": user["name"], "name": "datapusher"}
    )
    tokens = get_action("api_token_list")(context, {"user_id": user["name"]})
    datapusher = [token for token in tokens if token["name"] == "datapusher"]
    assert len(datapusher) == 2
    first_owner = get_user_from_token(first["token"], update_access_time=False)
    second_owner = get_user_from_token(second["token"], update_access_time=False)
    assert first_owner is not None
    assert second_owner is not None
    assert first_owner.name == user["name"]
    assert second_owner.name == user["name"]


@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_denied_token_create_does_not_revoke_another_users_session():
    victim = factories.User()
    attacker = factories.User()
    victim_context = {"ignore_auth": True, "user": victim["name"]}
    created = get_action("api_token_create")(
        victim_context, {"user": victim["name"], "name": "frontend_token"}
    )

    with pytest.raises(NotAuthorized):
        get_action("api_token_create")(
            {"user": attacker["name"]},
            {"user": victim["name"], "name": "frontend_token"},
        )

    owner = get_user_from_token(created["token"], update_access_time=False)
    assert owner is not None
    assert owner.name == victim["name"]


@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_failed_token_create_preserves_existing_session():
    user = factories.User()
    context = {"ignore_auth": True, "user": user["name"]}
    created = get_action("api_token_create")(
        context, {"user": user["name"], "name": "frontend_token"}
    )

    with pytest.raises(ValidationError):
        get_action("api_token_create")(
            context, {"name": "frontend_token"}
        )

    owner = get_user_from_token(created["token"], update_access_time=False)
    assert owner is not None
    assert owner.name == user["name"]
