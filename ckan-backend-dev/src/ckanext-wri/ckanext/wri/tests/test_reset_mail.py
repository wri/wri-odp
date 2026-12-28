import socket
import smtplib
import threading
import time
from types import SimpleNamespace
from unittest.mock import patch

from ckanext.wri.lib import mailer


def _user():
    return SimpleNamespace(
        id="user-1",
        name="user",
        email="user@example.com",
        reset_key="reset-key",
        display_name="user",
    )


def setup_function():
    mailer.reset_reset_mail_delivery_for_tests()


def teardown_function():
    mailer.reset_reset_mail_delivery_for_tests()


def test_reset_mail_pool_drops_work_when_queue_is_full():
    started = threading.Event()
    release = threading.Event()
    delivered = []

    def _blocked_mail(user, subject, body, body_html):
        delivered.append(user.email)
        started.set()
        release.wait(timeout=2)

    with patch.object(mailer, "mail_worker_count", return_value=1), patch.object(
        mailer, "mail_queue_size", return_value=1
    ), patch.object(
        mailer, "_reset_email_content", return_value=("subject", "body")
    ), patch.object(mailer, "mail_user", side_effect=_blocked_mail):
        mailer.send_reset_email_async(_user())
        assert started.wait(timeout=1)
        mailer.send_reset_email_async(_user())
        mailer.send_reset_email_async(_user())
        release.set()
        deadline = time.time() + 2
        while len(delivered) < 2 and time.time() < deadline:
            time.sleep(0.01)

    assert len(delivered) == 2
    workers = [
        thread
        for thread in threading.enumerate()
        if thread.name == "wri-password-reset-mail"
    ]
    assert len(workers) == 1


def test_reset_mail_smtp_uses_delivery_timeout():
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    port = server.getsockname()[1]

    def _stall():
        conn, _addr = server.accept()
        time.sleep(2)
        conn.close()

    threading.Thread(target=_stall, daemon=True).start()
    mailer._install_smtp_timeout()
    mailer._mail_timeout.seconds = 0.3
    started = time.monotonic()
    try:
        try:
            smtplib.SMTP("127.0.0.1", port)
        except (OSError, smtplib.SMTPException):
            pass
        elapsed = time.monotonic() - started
    finally:
        mailer._mail_timeout.seconds = None
        server.close()

    assert elapsed < 1.5


def test_reset_mail_smtp_ssl_accepts_delivery_timeout():
    mailer._install_smtp_timeout()
    mailer._mail_timeout.seconds = 15
    smtp = None
    try:
        smtp = smtplib.SMTP_SSL()
        assert smtp.timeout == 15
    finally:
        mailer._mail_timeout.seconds = None
        if smtp is not None:
            smtp.close()
