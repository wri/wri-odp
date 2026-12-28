import threading
import time

import jwt
import pytest
from ckan.lib.api_token import encode as encode_api_token
from ckan.lib.api_token import get_user_from_token
from ckan.logic import NotAuthorized, ValidationError, get_action
from ckan import model
from ckan.model import ApiToken, Session, User
from sqlalchemy import text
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
    assert api_token_logic.ttl_for_name("frontend-sysadmin") == (
        api_token_logic.DEFAULT_PERSISTENT_TTL_SECONDS
    )
    assert api_token_logic.ttl_for_name("frontend-sysadmin-1730000000") == (
        api_token_logic.DEFAULT_PERSISTENT_TTL_SECONDS
    )
    assert api_token_logic.ttl_for_name("local-dev-token") == (
        api_token_logic.DEFAULT_PERSISTENT_TTL_SECONDS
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


def test_enforce_expiry_accepts_recent_legacy_token_without_exp():
    payload = {"jti": "abc", "iat": int(time.time())}
    assert api_token_logic.enforce_expiry(payload) == payload


def test_enforce_expiry_rejects_legacy_token_past_synthetic_ttl():
    issued_at = int(time.time()) - api_token_logic.DEFAULT_PERSISTENT_TTL_SECONDS - 10
    assert api_token_logic.enforce_expiry({"jti": "abc", "iat": issued_at}) == {}


def test_legacy_ttl_keeps_session_and_service_lifetimes():
    assert api_token_logic.legacy_ttl_for_name("frontend_token") == (
        api_token_logic.DEFAULT_SESSION_TTL_SECONDS
    )
    assert api_token_logic.legacy_ttl_for_name("datapusher") == (
        api_token_logic.DEFAULT_SERVICE_TTL_SECONDS
    )
    assert api_token_logic.legacy_ttl_for_name("old-admin-credential") == (
        api_token_logic.DEFAULT_PERSISTENT_TTL_SECONDS
    )
    assert api_token_logic.legacy_ttl_for_name(None) == (
        api_token_logic.DEFAULT_PERSISTENT_TTL_SECONDS
    )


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
    assert claims["exp"] == claims["iat"] + api_token_logic.DEFAULT_API_TTL_SECONDS
    owner = get_user_from_token(created["token"], update_access_time=False)
    assert owner is not None
    assert owner.name == user["name"]


@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_persistent_name_does_not_extend_regular_user_token():
    user = factories.User()
    for name in ("frontend-sysadmin", "ckan-api-key-mine"):
        created = get_action("api_token_create")(
            {"user": user["name"]}, {"user": user["name"], "name": name}
        )
        claims = jwt.decode(created["token"], options={"verify_signature": False})
        assert claims["exp"] == (
            claims["iat"] + api_token_logic.DEFAULT_API_TTL_SECONDS
        )


@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_persistent_token_create_uses_long_ttl():
    user = factories.Sysadmin()
    created = get_action("api_token_create")(
        {"ignore_auth": True, "user": user["name"]},
        {"user": user["name"], "name": "frontend-sysadmin"},
    )
    claims = jwt.decode(created["token"], options={"verify_signature": False})
    assert claims["exp"] == (
        claims["iat"] + api_token_logic.DEFAULT_PERSISTENT_TTL_SECONDS
    )


@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_recent_legacy_token_without_exp_still_authenticates():
    user = factories.User()
    token_obj = ApiToken(user_id=User.get(user["name"]).id, name="legacy")
    token_obj.save()
    encoded = encode_api_token({"jti": token_obj.id, "iat": int(time.time())})
    owner = get_user_from_token(encoded, update_access_time=False)
    assert owner is not None
    assert owner.name == user["name"]


@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_legacy_sysadmin_token_uses_persistent_ttl():
    user = factories.User()
    token_obj = ApiToken(
        user_id=User.get(user["name"]).id, name="frontend-sysadmin"
    )
    token_obj.save()
    issued_at = int(time.time()) - api_token_logic.DEFAULT_API_TTL_SECONDS - 10
    encoded = encode_api_token({"jti": token_obj.id, "iat": issued_at})
    owner = get_user_from_token(encoded, update_access_time=False)
    assert owner is not None
    assert owner.name == user["name"]


@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_legacy_unrecognized_token_uses_persistent_ttl():
    user = factories.User()
    token_obj = ApiToken(
        user_id=User.get(user["name"]).id, name="old-admin-credential"
    )
    token_obj.save()
    issued_at = int(time.time()) - api_token_logic.DEFAULT_API_TTL_SECONDS - 10
    encoded = encode_api_token({"jti": token_obj.id, "iat": issued_at})
    owner = get_user_from_token(encoded, update_access_time=False)
    assert owner is not None
    assert owner.name == user["name"]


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
def test_concurrent_frontend_token_create_keeps_one_valid_token():
    user = factories.User()
    context = {"ignore_auth": True, "user": user["name"]}
    tokens: list[str] = []
    errors: list[BaseException] = []

    def mint() -> None:
        try:
            created = get_action("api_token_create")(
                dict(context), {"user": user["name"], "name": "frontend_token"}
            )
            tokens.append(created["token"])
        except BaseException as exc:
            errors.append(exc)

    workers = [threading.Thread(target=mint) for _ in range(2)]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join(timeout=15)

    assert errors == []
    assert len(tokens) == 2
    listed = get_action("api_token_list")(context, {"user_id": user["name"]})
    frontend = [token for token in listed if token["name"] == "frontend_token"]
    assert len(frontend) == 1
    valid = [
        token
        for token in tokens
        if get_user_from_token(token, update_access_time=False) is not None
    ]
    assert len(valid) == 1


@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_frontend_token_create_releases_advisory_lock():
    user = factories.User()
    context = {"ignore_auth": True, "user": user["name"]}
    get_action("api_token_create")(
        context, {"user": user["name"], "name": "frontend_token"}
    )

    lock_id = api_token_logic._advisory_lock_id(
        api_token_logic._canonical_user_key(user["name"])
    )
    unsigned = lock_id & 0xFFFFFFFFFFFFFFFF
    connection = Session.get_bind().connect()
    try:
        held = connection.execute(
            text(
                """
                SELECT count(*) FROM pg_locks
                WHERE locktype = 'advisory'
                  AND classid = :classid
                  AND objid = :objid
                  AND objsubid = 1
                  AND granted
                """
            ),
            {
                "classid": (unsigned >> 32) & 0xFFFFFFFF,
                "objid": unsigned & 0xFFFFFFFF,
            },
        ).scalar()
        assert held == 0
    finally:
        connection.close()


@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_mint_rotated_token_does_not_commit_parent_session():
    owner = factories.Sysadmin()
    package = model.Package(
        name="uncommitted-datapusher-pkg", title="pending dataset"
    )
    Session.add(package)
    Session.flush()
    package_id = package.id

    try:
        token = api_token_logic.mint_rotated_token(
            {"ignore_auth": True}, owner["name"], "datapusher"
        )
        assert token
        authenticated = get_user_from_token(token, update_access_time=False)
        assert authenticated is not None
        assert authenticated.name == owner["name"]

        Session.rollback()
        Session.expire_all()
        leftover = Session.query(model.Package).filter_by(id=package_id).first()
        assert leftover is None
    finally:
        leftover = Session.query(model.Package).filter_by(id=package_id).first()
        if leftover is not None:
            Session.delete(leftover)
            Session.commit()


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
