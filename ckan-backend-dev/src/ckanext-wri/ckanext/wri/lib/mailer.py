import codecs
import logging
import os
import threading
from types import SimpleNamespace

import ckan.model as model
from ckan.common import config
from ckan.lib.base import render
from ckan.lib.mailer import MailerException, create_reset_key, mail_user

log = logging.getLogger(__name__)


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

    def _worker():
        try:
            if app is not None:
                with app.app_context():
                    mail_user(snapshot, subject, body, body)
            else:
                mail_user(snapshot, subject, body, body)
        except Exception:
            log.exception("Failed to send password reset email")

    threading.Thread(
        target=_worker, name="wri-password-reset-mail", daemon=True
    ).start()
