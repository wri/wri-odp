import pytest
from ckan import model
import ckan.tests.factories as factories

from ckanext.wri.logic.totp import totp
from ckanext.wri.logic.user_login import user_login
from ckanext.wri.logic.user_mfa import mfa_enabled


def _context():
    return {"model": model, "session": model.Session}


def _login(user, password, totp_code=None):
    called = []

    def next_func(context, data_dict):
        called.append(data_dict)
        return {"name": user["name"], "frontend_token": "minted"}

    data = {"id": user["name"], "password": password}
    if totp_code is not None:
        data["totp"] = totp_code
    result = user_login(next_func, _context(), data)
    return result, called


@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_password_login_requires_mfa_setup_before_token():
    password = "correct-horse-battery"
    user = factories.User(password=password)
    result, called = _login(user, password)
    assert called == []
    assert result.get("mfa_setup_required") is True
    assert result.get("mfa_secret")
    assert "frontend_token" not in result


@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_mfa_setup_with_valid_code_completes_login():
    password = "correct-horse-battery"
    user = factories.User(password=password)
    setup, _ = _login(user, password)
    code = totp(setup["mfa_secret"])
    result, called = _login(user, password, code)
    assert called
    assert result["frontend_token"] == "minted"
    user_obj = model.User.get(user["name"])
    assert mfa_enabled(user_obj)


@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_enabled_mfa_requires_code_and_rejects_wrong_code():
    password = "correct-horse-battery"
    user = factories.User(password=password)
    setup, _ = _login(user, password)
    _login(user, password, totp(setup["mfa_secret"]))

    challenge, called = _login(user, password)
    assert called == []
    assert challenge.get("mfa_required") is True

    bad, called = _login(user, password, "000000")
    assert called == []
    assert bad.get("error_summary", {}).get("auth")

    ok, called = _login(user, password, totp(setup["mfa_secret"]))
    assert called
    assert ok["frontend_token"] == "minted"


@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_sso_login_skips_mfa():
    called = []

    def next_func(context, data_dict):
        called.append(data_dict)
        return {"name": "sso-user"}

    data_dict = {"from_azure": True, "id_token": "jwt"}
    result = user_login(next_func, _context(), data_dict)
    assert called == [data_dict]
    assert result["name"] == "sso-user"
