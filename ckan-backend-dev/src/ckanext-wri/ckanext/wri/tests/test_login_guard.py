from types import SimpleNamespace

import pytest
from flask import Flask
from ckan import model
import ckan.tests.factories as factories

from ckanext.wri.logic import login_guard
from ckanext.wri.plugin import WriPlugin


def setup_function():
    login_guard._MEMORY.clear()
    login_guard._memory_ops = 0
    login_guard._guard_redis_client = None
    login_guard._guard_redis_retry_at = 0.0


def test_memory_ttl_deletes_expired_lock(monkeypatch):
    monkeypatch.setattr(login_guard, "_redis", lambda: None)
    login_guard._memory_set("wri:login:lock:acct:probe", 1, 1)
    login_guard._MEMORY["wri:login:lock:acct:probe"] = (1, 0)
    assert login_guard._memory_ttl("wri:login:lock:acct:probe") == 0
    assert "wri:login:lock:acct:probe" not in login_guard._MEMORY


def test_memory_fallback_evicts_expired_keys_without_revisit(monkeypatch):
    monkeypatch.setattr(login_guard, "_redis", lambda: None)
    monkeypatch.setattr(login_guard, "_MEMORY_SWEEP_EVERY", 1)
    login_guard._MEMORY["stale"] = (1, 0)
    login_guard._memory_set("fresh", 1, 60)
    assert "stale" not in login_guard._MEMORY
    assert "fresh" in login_guard._MEMORY


def test_memory_fallback_caps_unique_keys(monkeypatch):
    monkeypatch.setattr(login_guard, "_redis", lambda: None)
    monkeypatch.setattr(login_guard, "_MEMORY_MAX_KEYS", 3)
    for index in range(6):
        login_guard._memory_set(f"acct-{index}", 1, 60)
    assert len(login_guard._MEMORY) <= 3


def test_normalize_account_lowercases_and_strips():
    assert login_guard.normalize_account("  Admin@WRI.ORG ") == "admin@wri.org"


def test_account_locks_after_max_failures():
    account = "probe-user"
    ip = "203.0.113.10"
    for _ in range(login_guard.DEFAULT_MAX_ACCOUNT_FAILURES):
        assert login_guard.lock_retry_after(account, ip) == 0
        login_guard.record_failure(account, ip)
    assert login_guard.lock_retry_after(account, ip) > 0


def test_success_clears_account_lock_and_failures():
    account = "probe-user"
    ip = "203.0.113.11"
    for _ in range(login_guard.DEFAULT_MAX_ACCOUNT_FAILURES):
        login_guard.record_failure(account, ip)
    login_guard.record_success(account)
    assert login_guard.lock_retry_after(account, ip) == 0


def test_login_api_failure_detects_ckan_error_payload():
    class Req:
        path = "/api/3/action/user_login"

    class Resp:
        status_code = 200

        def get_json(self, silent=True):
            return {
                "success": True,
                "result": {"errors": {"auth": ["incorrect"]}},
            }

    assert login_guard.login_failed(Req(), Resp()) is True
    assert login_guard.login_succeeded(Req(), Resp()) is False


def test_mfa_challenge_is_not_counted_as_login_failure():
    class Req:
        path = "/api/3/action/user_login"

    class Resp:
        status_code = 200

        def get_json(self, silent=True):
            return {
                "success": True,
                "result": {
                    "mfa_required": True,
                    "errors": {"mfa": ["Authentication code required"]},
                },
            }

    assert login_guard.login_failed(Req(), Resp()) is False
    assert login_guard.login_succeeded(Req(), Resp()) is False


def test_account_from_request_reads_json_and_form_api_bodies():
    class JsonReq:
        path = "/api/3/action/user_login"
        is_json = True
        data = b""
        form = {}

        def get_json(self, silent=True):
            return {"id": "  Admin ", "password": "secret"}

    class FormReq:
        path = "/api/3/action/user_login"
        is_json = False
        data = b""
        form = {"id": "Probe-User", "password": "secret"}

        def get_json(self, silent=True):
            return None

    class RawFormReq:
        path = "/api/action/user_login"
        is_json = False
        data = b"login=FormUser&password=secret"
        form = {"login": "FormUser", "password": "secret"}

        def get_json(self, silent=True):
            return None

    class JsonFormReq:
        path = "/api/3/action/user_login"
        is_json = False
        data = b'{"id":"Victim","password":"wrong"}=1'
        form = {'{"id":"Victim","password":"wrong"}': "1"}

        def get_json(self, silent=True):
            return None

    class EmptyJsonFormReq:
        path = "/api/action/user_login"
        is_json = False
        data = b'{"login":"FormVictim","password":"wrong"}='
        form = {'{"login":"FormVictim","password":"wrong"}': ""}

        def get_json(self, silent=True):
            return None

    assert login_guard.account_from_request(JsonReq()) == "admin"
    assert login_guard.account_from_request(FormReq()) == "probe-user"
    assert login_guard.account_from_request(RawFormReq()) == "formuser"
    assert login_guard.account_from_request(JsonFormReq()) == "victim"
    assert login_guard.account_from_request(EmptyJsonFormReq()) == "formvictim"


@pytest.mark.usefixtures("with_plugins")
def test_username_and_email_share_one_account_limit():
    user = factories.User()
    user_obj = model.User.get(user["name"])
    user_id, email = user_obj.id, user_obj.email
    ip = "203.0.113.14"
    assert login_guard.canonical_account(user["name"].upper()) == user_id
    assert login_guard.canonical_account(user_id) == user_id
    assert login_guard.canonical_account(email.upper()) == user_id
    assert login_guard.canonical_account("no-such-user") == "no-such-user"

    for _ in range(login_guard.DEFAULT_MAX_ACCOUNT_FAILURES):
        login_guard.record_failure(
            login_guard.canonical_account(user["name"]), ip
        )
    assert (
        login_guard.lock_retry_after(login_guard.canonical_account(email), ip)
        > 0
    )


def test_non_string_identifiers_do_not_break_the_login_guard(monkeypatch):
    monkeypatch.setattr(login_guard, "_redis", lambda: None)
    app = Flask(__name__)
    app.add_url_rule(
        "/api/3/action/user_login",
        "login",
        lambda: ({"success": False}, 403),
        methods=["POST"],
    )
    WriPlugin.make_middleware(SimpleNamespace(), app, {})
    client = app.test_client()

    for body in (
        {"id": 42, "password": "wrong"},
        {"id": ["alice"], "password": "wrong"},
        {"login": {"name": "alice"}, "password": "wrong"},
    ):
        assert client.post("/api/3/action/user_login", json=body).status_code == 403


def _sso_login_app(monkeypatch, result):
    monkeypatch.setattr(login_guard, "_redis", lambda: None)
    app = Flask(__name__)
    app.add_url_rule(
        "/api/3/action/user_login",
        "login",
        lambda: {"success": True, "result": result},
        methods=["POST"],
    )
    WriPlugin.make_middleware(SimpleNamespace(), app, {})
    return app.test_client()


def test_sso_success_clears_only_the_authenticated_account(monkeypatch):
    attacker, victim = "attacker-id", "victim-id"
    monkeypatch.setattr(
        login_guard, "canonical_account", lambda identifier: identifier
    )
    client = _sso_login_app(monkeypatch, {"id": attacker, "name": "attacker"})
    ip = "203.0.113.15"
    for _ in range(login_guard.DEFAULT_MAX_ACCOUNT_FAILURES - 1):
        login_guard.record_failure(victim, ip)
        login_guard.record_failure(attacker, ip)

    response = client.post(
        "/api/3/action/user_login",
        json={"id": victim, "from_azure": True, "id_token": "token"},
    )

    assert response.status_code == 200
    assert login_guard.lock_retry_after(attacker, "203.0.113.99") == 0
    assert login_guard._memory_get(login_guard._fail_account_key(attacker)) == 0
    assert (
        login_guard._memory_get(login_guard._fail_account_key(victim))
        == login_guard.DEFAULT_MAX_ACCOUNT_FAILURES - 1
    )


def test_sso_failures_do_not_count_against_the_submitted_account(monkeypatch):
    victim = "victim-id"
    monkeypatch.setattr(
        login_guard, "canonical_account", lambda identifier: identifier
    )
    errors = {"errors": {"auth": ["incorrect"]}}
    client = _sso_login_app(monkeypatch, errors)

    for _ in range(login_guard.DEFAULT_MAX_ACCOUNT_FAILURES):
        client.post(
            "/api/3/action/user_login",
            json={"id": victim, "from_okta": True, "id_token": "forged"},
            environ_base={"REMOTE_ADDR": "203.0.113.16"},
        )

    assert login_guard._memory_get(login_guard._fail_account_key(victim)) == 0
    assert login_guard.lock_retry_after(victim, "198.51.100.1") == 0


def test_login_paths_match_prefixed_and_unprefixed_urls():
    assert login_guard.is_login_api_path("/api/3/action/user_login")
    assert login_guard.is_login_api_path("/api/action/user_login")
    assert login_guard.is_login_api_path("/api/1/action/user_login")
    assert login_guard.is_login_api_path("/api/2/action/user_login")
    assert login_guard.is_login_api_path("/3/action/user_login")
    assert login_guard.is_login_api_path("/private-admin/api/action/user_login")
    assert login_guard.is_login_api_path("/private-admin/api/1/action/user_login")
    assert login_guard.is_login_api_path("/private-admin/3/action/user_login")
    assert login_guard.is_login_api_path("/api/03/action/user_login")
    assert login_guard.is_login_api_path("/003/action/user_login")
    assert not login_guard.is_login_api_path("/api/3/action/user_show")
    assert login_guard.is_login_web_path("/user/login")
    assert login_guard.is_login_web_path("/private-admin/en/user/login")


class _FailingRedis:
    def get(self, key):
        raise ConnectionError("redis down")

    def incr(self, key):
        raise ConnectionError("redis down")

    def expire(self, key, ttl):
        raise ConnectionError("redis down")

    def setex(self, key, ttl, value):
        raise ConnectionError("redis down")

    def ttl(self, key):
        raise ConnectionError("redis down")

    def delete(self, *keys):
        raise ConnectionError("redis down")


def test_guard_redis_client_sets_socket_timeouts(monkeypatch):
    captured = {}

    class _TimeoutRedis:
        @classmethod
        def from_url(cls, url, **kwargs):
            captured["url"] = url
            captured.update(kwargs)
            return cls()

    import redis

    monkeypatch.setattr(redis, "Redis", _TimeoutRedis)

    client = login_guard._redis()
    assert isinstance(client, _TimeoutRedis)
    assert captured["url"] == login_guard.toolkit.config.get("ckan.redis.url")
    assert captured["socket_connect_timeout"] == login_guard._REDIS_TIMEOUT_SECONDS
    assert captured["socket_timeout"] == login_guard._REDIS_TIMEOUT_SECONDS
    assert login_guard._redis() is client


def test_redis_command_failure_uses_memory_fallback(monkeypatch):
    monkeypatch.setattr(login_guard, "_redis", lambda: _FailingRedis())
    account = "probe-user"
    ip = "203.0.113.12"
    for _ in range(login_guard.DEFAULT_MAX_ACCOUNT_FAILURES):
        assert login_guard.lock_retry_after(account, ip) == 0
        login_guard.record_failure(account, ip)
    assert login_guard.lock_retry_after(account, ip) > 0
    login_guard.record_success(account)
    assert login_guard.lock_retry_after(account, ip) == 0


def test_failed_redis_command_pauses_further_redis_use():
    class _HungRedis:
        def get(self, key):
            raise TimeoutError("redis hung")

        def incr(self, key):
            raise TimeoutError("redis hung")

        def expire(self, key, ttl):
            raise TimeoutError("redis hung")

        def setex(self, key, ttl, value):
            raise TimeoutError("redis hung")

        def ttl(self, key):
            raise TimeoutError("redis hung")

        def delete(self, *keys):
            raise TimeoutError("redis hung")

    login_guard._guard_redis_client = _HungRedis()
    account = "probe-user"
    ip = "203.0.113.13"
    login_guard.record_failure(account, ip)
    assert login_guard._redis() is None
    assert login_guard.lock_retry_after(account, ip) == 0


def test_redis_write_is_mirrored_for_later_command_failure(monkeypatch):
    store = {}

    class _MemoryRedis:
        def get(self, key):
            item = store.get(key)
            return None if item is None else item[0]

        def incr(self, key):
            value = int(store.get(key, (0, 0))[0]) + 1
            ttl = store.get(key, (0, 60))[1]
            store[key] = (value, ttl)
            return value

        def expire(self, key, ttl):
            value = store.get(key, (0, ttl))[0]
            store[key] = (value, ttl)

        def setex(self, key, ttl, value):
            store[key] = (value, ttl)

        def ttl(self, key):
            item = store.get(key)
            return -2 if item is None else item[1]

        def delete(self, *keys):
            for key in keys:
                store.pop(key, None)

    monkeypatch.setattr(login_guard, "_redis", lambda: _MemoryRedis())
    account = "probe-user"
    ip = "203.0.113.13"
    for _ in range(login_guard.DEFAULT_MAX_ACCOUNT_FAILURES):
        login_guard.record_failure(account, ip)
    assert login_guard.lock_retry_after(account, ip) > 0

    monkeypatch.setattr(login_guard, "_redis", lambda: _FailingRedis())
    assert login_guard.lock_retry_after(account, ip) > 0


def test_client_ip_trusts_forwarded_header_only_from_private_proxy():
    class Req:
        def __init__(self, remote_addr, forwarded=None):
            self.remote_addr = remote_addr
            self.headers = {"X-Forwarded-For": forwarded} if forwarded else {}

    assert (
        login_guard.client_ip(Req("10.0.0.8", "203.0.113.40, 10.0.0.8"))
        == "203.0.113.40"
    )
    assert login_guard.client_ip(Req("8.8.8.8", "1.2.3.4")) == "8.8.8.8"
    assert login_guard.client_ip(Req("10.0.0.8", "not-an-ip")) == "10.0.0.8"
