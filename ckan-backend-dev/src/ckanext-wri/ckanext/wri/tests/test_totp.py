from ckanext.wri.logic.totp import generate_secret, totp, verify_totp


def test_generated_secret_verifies_current_code():
    secret = generate_secret()
    code = totp(secret, for_time=1_700_000_000)
    assert verify_totp(secret, code, for_time=1_700_000_000)


def test_totp_rejects_wrong_code():
    secret = generate_secret()
    assert verify_totp(secret, "000000", for_time=1_700_000_000) is False


def test_totp_accepts_adjacent_window():
    secret = generate_secret()
    previous = totp(secret, for_time=1_700_000_000 - 30)
    assert verify_totp(secret, previous, for_time=1_700_000_000)
