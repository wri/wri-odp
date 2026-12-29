import pytest
from ckanext.wri.tests.create_tables import create_tables
import http.server


@pytest.fixture
def clean_db(reset_db, migrate_db_for):
    reset_db()
    migrate_db_for("harvest")
    create_tables()


original_handle = http.server.BaseHTTPRequestHandler.handle


def safe_handle(self):
    try:
        original_handle(self)
    except ValueError as e:
        if "closed file" not in str(e):
            raise


@pytest.fixture(scope="session", autouse=True)
def patch_handler():
    http.server.BaseHTTPRequestHandler.handle = safe_handle


def _ensure_factory_password(kwargs):
    password = kwargs.get("password")
    if not isinstance(password, str) or len(password) < 12:
        kwargs["password"] = "correct-horse-battery"
    return kwargs


@pytest.fixture(scope="session", autouse=True)
def factory_passwords_meet_policy():
    """Faker's default factory password is 10 characters."""
    import ckan.tests.factories as factories

    for factory_cls in (factories.User, factories.Sysadmin):
        original = factory_cls._create.__func__

        def _create(cls, model_class, *args, _original=original, **kwargs):
            return _original(
                cls, model_class, *args, **_ensure_factory_password(kwargs)
            )

        factory_cls._create = classmethod(_create)


