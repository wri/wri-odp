import json
import uuid

import pytest
import unittest.mock as mock
from sqlalchemy import text

import ckan.tests.factories as factories
from ckan import model
from ckan.logic import NotAuthorized, NotFound, ValidationError, get_action


def _dataset(organization_id, **kwargs):
    kwargs.setdefault(
        "visibility_type", "private" if kwargs.get("private") else "public"
    )
    with mock.patch("ckan.plugins.toolkit.mail_user"):
        return factories.Dataset(
            owner_org=organization_id,
            technical_notes="http://example.com/technical_notes.pdf",
            authors=[{"name": "Datopian", "email": "datopian@example.com"}],
            maintainers=[{"name": "Datopian", "email": "datopian@example.com"}],
            **kwargs,
        )


def _anon_context():
    return {"model": model, "session": model.Session, "user": ""}


def _add_release_note(dataset_id, user_id, notes):
    # The mapped Activity model includes permission_labels. The test database
    # table does not, so insert the columns this action reads.
    model.Session.execute(
        text(
            """
            INSERT INTO activity
                (id, timestamp, user_id, object_id, activity_type, data)
            VALUES
                (:id, CURRENT_TIMESTAMP, :user_id, :object_id,
                 'changed package', :data)
            """
        ),
        {
            "id": str(uuid.uuid4()),
            "user_id": user_id,
            "object_id": dataset_id,
            "data": json.dumps({"package": {"release_notes": notes}}),
        },
    )
    model.Session.commit()


@pytest.mark.usefixtures("with_plugins", "clean_db")
def test_dataset_release_notes_binds_id_and_ignores_other_packages():
    user = factories.User()
    organization = factories.Organization()
    dataset = _dataset(organization["id"])
    other = _dataset(organization["id"])
    _add_release_note(dataset["id"], user["id"], "Public note")
    _add_release_note(dataset["id"], user["id"], "")
    _add_release_note(other["id"], user["id"], "Other package note")

    notes = get_action("dataset_release_notes")(
        _anon_context(), {"id": dataset["id"]}
    )

    assert [note["release_notes"] for note in notes] == ["Public note"]
    assert notes[0]["date"]

    by_name = get_action("dataset_release_notes")(
        _anon_context(), {"id": dataset["name"]}
    )
    assert [note["release_notes"] for note in by_name] == ["Public note"]


@pytest.mark.usefixtures("with_plugins", "clean_db")
def test_dataset_release_notes_rejects_sql_injection():
    payload = "' OR 1=1; SELECT pg_sleep(5)--"

    with pytest.raises(NotFound):
        get_action("dataset_release_notes")(_anon_context(), {"id": payload})


@pytest.mark.usefixtures("with_plugins", "clean_db")
def test_dataset_release_notes_hides_private_datasets_from_anonymous_users():
    user = factories.User()
    sysadmin = factories.Sysadmin()
    organization = factories.Organization()
    dataset = _dataset(organization["id"], private=True)
    _add_release_note(dataset["id"], user["id"], "Private note")

    with pytest.raises(NotAuthorized):
        get_action("dataset_release_notes")(
            _anon_context(), {"id": dataset["id"]}
        )

    notes = get_action("dataset_release_notes")(
        {"model": model, "session": model.Session, "user": sysadmin["name"]},
        {"id": dataset["id"]},
    )
    assert [note["release_notes"] for note in notes] == ["Private note"]


@pytest.mark.usefixtures("with_plugins", "clean_db")
def test_dataset_release_notes_requires_a_string_id():
    with pytest.raises(ValidationError):
        get_action("dataset_release_notes")(_anon_context(), {})

    with pytest.raises(ValidationError):
        get_action("dataset_release_notes")(
            _anon_context(), {"id": ["a", "b"]}
        )
