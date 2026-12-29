import logging
import time

import ckan.logic as logic
import ckanext.wri.lib.mailer as mailer
from ckan.common import _
from ckan.types import Context
from sqlalchemy import func

ValidationError = logic.ValidationError

log = logging.getLogger(__name__)

GENERIC_RESET_MESSAGE = "Password reset link sent to email address"
MIN_RESET_RESPONSE_SECONDS = 0.35


def password_reset(context: Context, data_dict: [str, any]):
    started = time.monotonic()
    try:
        email = data_dict.get("email")
        if not email or not isinstance(email, str) or not email.strip():
            raise ValidationError(
                {"email": [_("Please provide an email address")]}
            )
        email = email.strip()
        model = context["model"]
        session = context["session"]

        user = (
            session.query(model.User)
            .filter(func.lower(model.User.email) == email.lower())
            .first()
        )

        if not user:
            # Do not leak whether the email is registered or not
            mailer.dummy_reset_email_work()
            return GENERIC_RESET_MESSAGE

        try:
            mailer.ensure_reset_key(user)
            mailer.send_reset_email_async(user)
        except mailer.MailerException as e:
            log.exception(e)
        return GENERIC_RESET_MESSAGE
    finally:
        remaining = MIN_RESET_RESPONSE_SECONDS - (time.monotonic() - started)
        if remaining > 0:
            time.sleep(remaining)
