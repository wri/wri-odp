import uuid

import pytest
from ckan.logic import ValidationError, get_action
from ckan import model
import ckan.tests.factories as factories


def _sysadmin_context():
    admin = factories.Sysadmin(
        name=f"admin-{uuid.uuid4().hex[:10]}",
        email=f"admin-{uuid.uuid4().hex[:10]}@example.com",
    )
    return {
        "model": model,
        "session": model.Session,
        "user": admin["name"],
        "auth_user_obj": model.User.get(admin["name"]),
        "ignore_auth": True,
    }


def _user_dict(**kwargs):
    suffix = uuid.uuid4().hex[:10]
    data = {
        "name": f"user-{suffix}",
        "email": f"user-{suffix}@example.com",
        "password": "correct-horse-battery",
    }
    data.update(kwargs)
    return data


@pytest.mark.usefixtures("with_plugins")
def test_eight_digit_password_is_rejected():
    with pytest.raises(ValidationError) as exc:
        get_action("user_create")(_sysadmin_context(), _user_dict(password="12345678"))
    assert "password" in exc.value.error_dict


@pytest.mark.usefixtures("with_plugins")
def test_twelve_digit_password_is_rejected():
    with pytest.raises(ValidationError) as exc:
        get_action("user_create")(
            _sysadmin_context(), _user_dict(password="123456789012")
        )
    assert "password" in exc.value.error_dict


@pytest.mark.usefixtures("with_plugins")
def test_short_complex_password_is_rejected():
    with pytest.raises(ValidationError) as exc:
        get_action("user_create")(
            _sysadmin_context(), _user_dict(password="Short-1!")
        )
    assert "password" in exc.value.error_dict


@pytest.mark.usefixtures("with_plugins")
def test_passphrase_password_is_accepted():
    user = get_action("user_create")(_sysadmin_context(), _user_dict())
    assert user["name"]


@pytest.mark.usefixtures("with_plugins")
def test_user_update_rejects_eight_digit_password():
    context = _sysadmin_context()
    user = get_action("user_create")(context, _user_dict())
    with pytest.raises(ValidationError) as exc:
        get_action("user_update")(
            context,
            {
                "id": user["id"],
                "email": user["email"],
                "password": "12345678",
            },
        )
    assert "password" in exc.value.error_dict


@pytest.mark.usefixtures("with_plugins")
def test_password_cannot_match_username():
    data = _user_dict(name="username-long", password="username-long")
    with pytest.raises(ValidationError) as exc:
        get_action("user_create")(_sysadmin_context(), data)
    assert "password" in exc.value.error_dict
