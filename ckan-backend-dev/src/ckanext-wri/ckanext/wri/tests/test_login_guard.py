from ckanext.wri.logic import login_guard


def setup_function():
    login_guard._MEMORY.clear()
    login_guard._memory_ops = 0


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


def test_login_paths_match_prefixed_and_unprefixed_urls():
    assert login_guard.is_login_api_path("/api/3/action/user_login")
    assert login_guard.is_login_api_path("/private-admin/api/action/user_login")
    assert login_guard.is_login_web_path("/user/login")
    assert login_guard.is_login_web_path("/private-admin/en/user/login")
