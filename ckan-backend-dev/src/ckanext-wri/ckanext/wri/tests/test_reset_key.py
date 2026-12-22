from types import SimpleNamespace
from unittest.mock import patch

from ckanext.wri.lib import mailer


def test_ensure_reset_key_reuses_existing_key():
    user = SimpleNamespace(reset_key="existing-reset-key")
    with patch("ckanext.wri.lib.mailer.create_reset_key") as create_key:
        assert mailer.ensure_reset_key(user) == "existing-reset-key"
        create_key.assert_not_called()
    assert user.reset_key == "existing-reset-key"


def test_ensure_reset_key_creates_when_missing():
    user = SimpleNamespace(reset_key=None)

    def _create(target):
        target.reset_key = "fresh-reset-key"

    with patch(
        "ckanext.wri.lib.mailer.create_reset_key", side_effect=_create
    ) as create_key:
        assert mailer.ensure_reset_key(user) == "fresh-reset-key"
        create_key.assert_called_once_with(user)
