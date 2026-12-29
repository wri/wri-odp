from types import SimpleNamespace

import pytest
from flask import Flask
from ckan import model
import ckan.tests.factories as factories

from ckanext.wri.logic import login_guard, reset_guard
from ckanext.wri.plugin import WriPlugin


def setup_function():
    login_guard._MEMORY.clear()


def test_reset_paths_match_prefixed_and_unprefixed_urls():
    assert reset_guard.is_reset_api_path("/api/3/action/password_reset")
    assert reset_guard.is_reset_api_path("/api/action/password_reset")
    assert reset_guard.is_reset_api_path("/api/1/action/password_reset")
    assert reset_guard.is_reset_api_path("/api/2/action/password_reset")
    assert reset_guard.is_reset_api_path("/3/action/password_reset")
    assert reset_guard.is_reset_api_path(
        "/private-admin/en/api/action/password_reset"
    )
    assert reset_guard.is_reset_api_path(
        "/private-admin/api/1/action/password_reset"
    )
    assert reset_guard.is_reset_api_path("/private-admin/3/action/password_reset")
    assert reset_guard.is_reset_api_path("/api/03/action/password_reset")
    assert not reset_guard.is_reset_api_path("/api/3/action/user_login")


def test_reset_web_path_matches_only_the_request_form():
    assert reset_guard.is_reset_web_path("/user/reset")
    assert reset_guard.is_reset_web_path("/private-admin/en/user/reset/")
    assert not reset_guard.is_reset_web_path("/user/reset/some-user-id")


def test_web_reset_form_is_throttled(monkeypatch):
    monkeypatch.setattr(login_guard, "_redis", lambda: None)
    app = Flask(__name__)
    app.add_url_rule(
        "/user/reset", "reset", lambda: "sent", methods=["POST"]
    )
    WriPlugin.make_middleware(SimpleNamespace(), app, {})
    client = app.test_client()

    for _ in range(reset_guard.DEFAULT_MAX_EMAIL_REQUESTS):
        response = client.post("/user/reset", data={"user": "Victim@example.com"})
        assert response.status_code == 200
    response = client.post("/user/reset", data={"user": "victim@example.com"})
    assert response.status_code == 429
    assert int(response.headers["Retry-After"]) > 0
    assert not response.is_json


def test_email_locks_after_max_requests():
    email = "probe@example.com"
    ip = "203.0.113.20"
    for _ in range(reset_guard.DEFAULT_MAX_EMAIL_REQUESTS):
        assert reset_guard.retry_after(email, ip) == 0
        reset_guard.record_request(email, ip)
    assert reset_guard.retry_after(email, ip) > 0


def test_ip_locks_after_max_requests_across_emails():
    ip = "203.0.113.21"
    for index in range(reset_guard.DEFAULT_MAX_IP_REQUESTS):
        email = f"probe-{index}@example.com"
        assert reset_guard.retry_after(email, ip) == 0
        reset_guard.record_request(email, ip)
    assert reset_guard.retry_after("another@example.com", ip) > 0


def test_email_from_request_reads_json_encoded_form_body():
    class JsonFormReq:
        path = "/api/3/action/password_reset"
        is_json = False
        data = b'{"email":"Probe@Example.COM"}=1'
        form = {'{"email":"Probe@Example.COM"}': "1"}

        def get_json(self, silent=True):
            return None

    assert reset_guard.email_from_request(JsonFormReq()) == "probe@example.com"


def test_unknown_and_known_emails_share_the_same_limit():
    ip = "203.0.113.22"
    email = "missing@example.com"
    for _ in range(reset_guard.DEFAULT_MAX_EMAIL_REQUESTS):
        reset_guard.record_request(email, ip)
    assert reset_guard.retry_after(email, ip) > 0


@pytest.mark.usefixtures("with_plugins")
def test_username_and_user_id_share_the_recipient_email_limit(monkeypatch):
    monkeypatch.setattr(login_guard, "_redis", lambda: None)
    user = factories.User()
    user_obj = model.User.get(user["name"])
    email = user_obj.email
    assert reset_guard.canonical_reset_email(user["name"]) == email.lower()
    assert reset_guard.canonical_reset_email(user_obj.id) == email.lower()
    assert reset_guard.canonical_reset_email("no-such-user") == "no-such-user"

    app = Flask(__name__)
    app.add_url_rule(
        "/user/reset", "reset", lambda: "sent", methods=["POST"]
    )
    WriPlugin.make_middleware(SimpleNamespace(), app, {})
    client = app.test_client()

    for _ in range(reset_guard.DEFAULT_MAX_EMAIL_REQUESTS):
        response = client.post("/user/reset", data={"user": email})
        assert response.status_code == 200

    username_response = client.post(
        "/user/reset", data={"user": user["name"]}
    )
    user_id_response = client.post("/user/reset", data={"user": user_obj.id})
    assert username_response.status_code == 429
    assert user_id_response.status_code == 429
