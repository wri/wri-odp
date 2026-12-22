from ckanext.wri.logic import login_guard


def setup_function():
    login_guard._MEMORY.clear()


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
