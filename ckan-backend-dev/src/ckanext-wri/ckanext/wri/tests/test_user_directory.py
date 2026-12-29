import uuid

import pytest
from ckan.logic import NotAuthorized, get_action
from ckan import model
import ckan.tests.factories as factories


def _anon_context():
    return {"model": model, "session": model.Session, "user": ""}


def _user_context(user):
    return {
        "model": model,
        "session": model.Session,
        "user": user["name"],
        "auth_user_obj": model.User.get(user["name"]),
    }


def _unique_user(**kwargs):
    suffix = uuid.uuid4().hex[:10]
    data = {
        "name": f"user-{suffix}",
        "email": f"user-{suffix}@example.com",
    }
    data.update(kwargs)
    return factories.User(**data)


def _unique_sysadmin(**kwargs):
    suffix = uuid.uuid4().hex[:10]
    data = {
        "name": f"admin-{suffix}",
        "email": f"admin-{suffix}@example.com",
    }
    data.update(kwargs)
    return factories.Sysadmin(**data)


@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_anonymous_user_list_is_denied():
    _unique_user()
    with pytest.raises(NotAuthorized):
        get_action("user_list")(_anon_context(), {})


@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_anonymous_user_list_wri_is_denied():
    _unique_user()
    with pytest.raises(NotAuthorized):
        get_action("user_list_wri")(_anon_context(), {})


@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_authenticated_user_list_hides_sysadmin_flag():
    viewer = _unique_user()
    _unique_sysadmin()
    users = get_action("user_list")(_user_context(viewer), {})
    assert users
    others = [user for user in users if user.get("name") != viewer["name"]]
    assert others
    assert all("sysadmin" not in user for user in others)


@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_sysadmin_user_list_keeps_sysadmin_flag():
    sysadmin = _unique_sysadmin()
    users = get_action("user_list")(_user_context(sysadmin), {})
    assert any(user.get("sysadmin") is True for user in users)


@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_anonymous_user_show_hides_sysadmin_and_email_hash():
    sysadmin = _unique_sysadmin()
    user = get_action("user_show")(_anon_context(), {"id": sysadmin["name"]})
    assert user["name"] == sysadmin["name"]
    assert "sysadmin" not in user
    assert "email_hash" not in user
    assert "last_active" not in user


@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_ignore_auth_user_list_keeps_sysadmin_flag():
    viewer = _unique_user()
    _unique_sysadmin()
    context = _user_context(viewer)
    context["ignore_auth"] = True
    users = get_action("user_list")(context, {})
    assert any(user.get("sysadmin") is True for user in users)


@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_authenticated_user_list_wri_returns_users_without_sysadmin_flag():
    viewer = _unique_user()
    _unique_user()
    users = get_action("user_list_wri")(_user_context(viewer), {})
    assert users
    others = [user for user in users if user.get("name") != viewer["name"]]
    assert others
    assert all("sysadmin" not in user for user in others)
    assert all("organizations" in user for user in users)
