import codecs
import inspect
import logging
import os
import queue
import smtplib
import socket
import threading
from types import SimpleNamespace

import ckan.model as model
from ckan.common import config
from ckan.lib.base import render
from ckan.lib.mailer import MailerException, create_reset_key, mail_user

log = logging.getLogger(__name__)

DEFAULT_MAIL_WORKERS = 4
DEFAULT_MAIL_QUEUE = 32
DEFAULT_MAIL_TIMEOUT_SECONDS = 15
_SMTP_DEFAULT_TIMEOUT = socket._GLOBAL_DEFAULT_TIMEOUT
_STOP = object()
_mail_timeout = threading.local()
_pool_lock = threading.Lock()
_delivery_queue: queue.Queue | None = None
_delivery_workers: list[threading.Thread] = []


def get_reset_link(user: model.User) -> str:
    odp_url = config.get("ckanext.wri.odp_url")
    return "{}/auth/password-reset?token={}&user_id={}".format(
        odp_url, user.reset_key, user.id
    )


def get_reset_link_body(user: model.User) -> str:
    extra_vars = {
        "reset_link": get_reset_link(user),
        "site_title": "WRI Open Data Portal",
        "site_url": config.get("ckanext.wri.odp_url"),
        "user_name": user.name,
    }
    # NOTE: This template is translated
    return render("emails/reset_password.txt", extra_vars)


def ensure_reset_key(user: model.User) -> str:
    """Keep an outstanding reset key so a new request cannot invalidate it."""
    if user.reset_key:
        return user.reset_key
    create_reset_key(user)
    return user.reset_key


def _reset_email_content(user: model.User) -> tuple[str, str]:
    body = get_reset_link_body(user)
    extra_vars = {"site_title": config.get("ckan.site_title")}
    subject = render("emails/reset_password_subject.txt", extra_vars)

    # Make sure we only use the first line
    subject = subject.split("\n")[0]
    return subject, body


def send_reset_email(user: model.User) -> None:
    subject, body = _reset_email_content(user)
    mail_user(user, subject, body, body)


def send_reset_link(user: model.User) -> None:
    ensure_reset_key(user)
    send_reset_email(user)


def _dummy_reset_key() -> str:
    return codecs.encode(os.urandom(16), "hex").decode()


def dummy_reset_email_work() -> None:
    """Match template rendering done for a registered address."""
    dummy = SimpleNamespace(
        id="0",
        name="user",
        email="user@example.invalid",
        reset_key=_dummy_reset_key(),
        display_name="user",
    )
    try:
        _reset_email_content(dummy)
    except Exception:
        log.debug("Dummy password reset render failed", exc_info=True)


def _config_int(key: str, default: int) -> int:
    raw = config.get(key, default)
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return default
    return value if value > 0 else default


def mail_worker_count() -> int:
    return _config_int(
        "ckanext.wri.password_reset.mail_workers", DEFAULT_MAIL_WORKERS
    )


def mail_queue_size() -> int:
    return _config_int(
        "ckanext.wri.password_reset.mail_queue", DEFAULT_MAIL_QUEUE
    )


def mail_timeout_seconds() -> int:
    return _config_int(
        "ckanext.wri.password_reset.mail_timeout",
        DEFAULT_MAIL_TIMEOUT_SECONDS,
    )


def _timeout_is_keyword_only(init, default: bool) -> bool:
    try:
        param = inspect.signature(init).parameters.get("timeout")
    except (TypeError, ValueError):
        return default
    if param is None:
        return default
    return param.kind is inspect.Parameter.KEYWORD_ONLY


def _smtp_init_with_timeout(orig, keyword_only_timeout: bool):
    def _init(self, *args, **kwargs):
        timeout = getattr(_mail_timeout, "seconds", None)
        if timeout is not None:
            if "timeout" in kwargs:
                if kwargs["timeout"] is _SMTP_DEFAULT_TIMEOUT:
                    kwargs["timeout"] = timeout
            elif keyword_only_timeout:
                kwargs["timeout"] = timeout
            elif len(args) < 4:
                kwargs["timeout"] = timeout
        return orig(self, *args, **kwargs)

    _init._wri_reset_timeout_patch = True
    return _init


def _install_smtp_timeout() -> None:
    if getattr(smtplib.SMTP.__init__, "_wri_reset_timeout_patch", False):
        return
    smtp_init = smtplib.SMTP.__init__
    ssl_init = smtplib.SMTP_SSL.__init__
    smtplib.SMTP.__init__ = _smtp_init_with_timeout(
        smtp_init,
        _timeout_is_keyword_only(smtp_init, default=False),
    )
    smtplib.SMTP_SSL.__init__ = _smtp_init_with_timeout(
        ssl_init,
        _timeout_is_keyword_only(ssl_init, default=True),
    )


def _delivery_worker(delivery_queue: queue.Queue) -> None:
    while True:
        job = delivery_queue.get()
        try:
            if job is _STOP:
                return
            job()
        except Exception:
            log.exception("Failed to send password reset email")
        finally:
            delivery_queue.task_done()


def _ensure_delivery_pool() -> queue.Queue:
    global _delivery_queue
    with _pool_lock:
        if _delivery_queue is not None:
            return _delivery_queue
        _install_smtp_timeout()
        _delivery_queue = queue.Queue(maxsize=mail_queue_size())
        for _ in range(mail_worker_count()):
            worker = threading.Thread(
                target=_delivery_worker,
                args=(_delivery_queue,),
                name="wri-password-reset-mail",
                daemon=True,
            )
            worker.start()
            _delivery_workers.append(worker)
        return _delivery_queue


def reset_reset_mail_delivery_for_tests() -> None:
    """Stop delivery workers so tests can rebuild the pool."""
    global _delivery_queue
    with _pool_lock:
        delivery_queue = _delivery_queue
        workers = list(_delivery_workers)
        _delivery_queue = None
        _delivery_workers.clear()
    if delivery_queue is None:
        return
    for _ in workers:
        while True:
            try:
                delivery_queue.put(_STOP, timeout=0.1)
                break
            except queue.Full:
                try:
                    delivery_queue.get_nowait()
                    delivery_queue.task_done()
                except queue.Empty:
                    pass
    for worker in workers:
        worker.join(timeout=1)


def send_reset_email_async(user: model.User) -> None:
    """Send the reset email off the request path so SMTP time is not observable."""
    subject, body = _reset_email_content(user)
    snapshot = SimpleNamespace(
        id=user.id,
        name=user.name,
        email=user.email,
        reset_key=user.reset_key,
        display_name=getattr(user, "display_name", None) or user.name,
    )
    app = None
    try:
        from flask import current_app

        app = current_app._get_current_object()
    except Exception:
        log.debug("No Flask app for password reset mail thread", exc_info=True)

    timeout = mail_timeout_seconds()

    def _deliver():
        _mail_timeout.seconds = timeout
        try:
            if app is not None:
                with app.app_context():
                    mail_user(snapshot, subject, body, body)
            else:
                mail_user(snapshot, subject, body, body)
        except Exception:
            log.exception("Failed to send password reset email")
        finally:
            _mail_timeout.seconds = None

    delivery_queue = _ensure_delivery_pool()
    try:
        delivery_queue.put_nowait(_deliver)
    except queue.Full:
        # Keep the public reset response generic even when delivery is saturated.
        log.warning("Password reset delivery queue is full")
