from ckanext.wri.logic import login_guard, reset_guard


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
