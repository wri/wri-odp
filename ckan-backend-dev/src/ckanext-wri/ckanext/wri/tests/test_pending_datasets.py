import pytest
from sqlalchemy import text

import ckan.tests.factories as factories
from ckan.lib.search import SearchIndexError
from ckan.logic import NotAuthorized, ValidationError, get_action
from ckan import model
from ckanext.wri.model.pending_datasets import PendingDatasets
import unittest.mock as mock


@mock.patch("ckan.plugins.toolkit.mail_user")
@pytest.mark.usefixtures(
    "with_plugins", "test_request_context"
)
def test_pending_dataset_create(mail_user):
    user = factories.Sysadmin()
    organization = factories.Organization()
    dataset = factories.Dataset(
        notes="My dataset description",
        private=False,
        rw_dataset=True,
        title="My dataset",
        wri_data=False,
        owner_org=organization['id'],
        technical_notes="http://example.com/technical_notes.pdf",
        connectorType="rest",
        provider="cartodb",
        connectorUrl="https://example.com/api/data",
        authors=[{"name": "Datopian", "email": "datopian@example.com"}],
        maintainers=[{"name": "Datopian", "email": "datopian@example.com"}]
    )

    data_dict = {
        "package_id": dataset["id"],
        "package_data": dataset,
    }
    context = {
        "user": user["name"],
        "user_obj": user,
    }
    context["auth_user_obj"] = model.User.get(context["user"])
    data_dict["creator_id"] = model.User.get(context["user"]).id

    result = get_action("pending_dataset_create")(context, data_dict)

    assert result["package_id"] == dataset["id"]
    assert result["package_data"] == dataset


@mock.patch("ckan.plugins.toolkit.mail_user")
@pytest.mark.usefixtures(
    "with_plugins", "test_request_context"
)
def test_pending_dataset_show(mail_user):
    user = factories.Sysadmin()
    organization = factories.Organization()
    dataset = factories.Dataset(
        notes="My dataset description",
        private=False,
        rw_dataset=True,
        title="My dataset",
        wri_data=False,
        owner_org=organization['id'],
        technical_notes="http://example.com/technical_notes.pdf",
        connectorType="rest",
        provider="cartodb",
        connectorUrl="https://example.com/api/data",
        authors=[{"name": "Datopian", "email": "datopian@example.com"}],
        maintainers=[{"name": "Datopian", "email": "datopian@example.com"}]
    )

    data_dict = {
        "package_id": dataset["id"],
        "package_data": dataset,
    }
    context = {
        "user": user["name"],
        "user_obj": user,
    }
    context["auth_user_obj"] = model.User.get(context["user"])
    data_dict["creator_id"] = model.User.get(context["user"]).id

    get_action("pending_dataset_create")(context, data_dict)

    result = get_action("pending_dataset_show")(context, {"package_id": dataset["id"]})

    assert result["package_id"] == dataset["id"]
    assert result["package_data"] == dataset


@mock.patch("ckan.plugins.toolkit.mail_user")
@pytest.mark.usefixtures(
    "with_plugins", "test_request_context"
)
def test_pending_dataset_update(mail_user):
    user = factories.Sysadmin()
    organization = factories.Organization()
    dataset = factories.Dataset(
        notes="My dataset description",
        private=False,
        rw_dataset=True,
        title="My dataset",
        wri_data=False,
        owner_org=organization['id'],
        technical_notes="http://example.com/technical_notes.pdf",
        connectorType="rest",
        provider="cartodb",
        connectorUrl="https://example.com/api/data",
        authors=[{"name": "Datopian", "email": "datopian@example.com"}],
        maintainers=[{"name": "Datopian", "email": "datopian@example.com"}]
    )

    data_dict = {
        "package_id": dataset["id"],
        "package_data": dataset,
    }
    context = {
        "model": model,
        "session": model.Session,
        "user": user["name"],
        "user_obj": user,
    }
    context["auth_user_obj"] = model.User.get(context["user"])
    data_dict["creator_id"] = model.User.get(context["user"]).id

    get_action("pending_dataset_create")(context, data_dict)

    result = get_action("pending_dataset_show")(context, {"package_id": dataset["id"]})

    assert result["package_id"] == dataset["id"]
    assert result["package_data"] == dataset

    dataset["title"] = "New Title"

    data_dict = {
        "package_id": dataset["id"],
        "package_data": dataset,
    }

    result = get_action("pending_dataset_update")(context, data_dict)

    assert result["package_id"] == dataset["id"]
    assert result["package_data"] == dataset
    assert result["package_data"]["title"] == "New Title"


@mock.patch("ckan.plugins.toolkit.mail_user")
@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_pending_dataset_update_waits_for_the_package_row_lock(mail_user):
    user = factories.Sysadmin()
    organization = factories.Organization()
    dataset = factories.Dataset(
        notes="My dataset description",
        private=False,
        rw_dataset=True,
        title="My dataset",
        wri_data=False,
        owner_org=organization["id"],
        technical_notes="http://example.com/technical_notes.pdf",
        connectorType="rest",
        provider="cartodb",
        connectorUrl="https://example.com/api/data",
        authors=[{"name": "Datopian", "email": "datopian@example.com"}],
        maintainers=[{"name": "Datopian", "email": "datopian@example.com"}],
    )
    context = {
        "model": model,
        "session": model.Session,
        "user": user["name"],
        "ignore_auth": True,
    }
    get_action("pending_dataset_create")(
        context,
        {"package_id": dataset["id"], "package_data": dataset},
    )
    # Approval holds this lock from the timestamp check through the delete.
    connection = model.Session.get_bind().connect()
    transaction = connection.begin()
    connection.execute(
        text("SELECT id FROM package WHERE id = :id FOR UPDATE"),
        {"id": dataset["id"]},
    )
    model.Session.execute(text("SET lock_timeout = '500ms'"))
    dataset["title"] = "Saved during approval"
    try:
        with pytest.raises(ValidationError):
            get_action("pending_dataset_update")(
                context,
                {"package_id": dataset["id"], "package_data": dataset},
            )
        stored = get_action("pending_dataset_show")(
            {"ignore_auth": True}, {"package_id": dataset["id"]}
        )
        assert stored["package_data"]["title"] == "My dataset"
    finally:
        transaction.rollback()
        connection.close()
        model.Session.rollback()
        model.Session.execute(text("SET lock_timeout = 0"))
        model.Session.commit()

    dataset["title"] = "Saved after approval"
    result = get_action("pending_dataset_update")(
        context,
        {"package_id": dataset["id"], "package_data": dataset},
    )
    assert result["package_data"]["title"] == "Saved after approval"


@mock.patch("ckan.plugins.toolkit.mail_user")
@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_pending_dataset_update_rejects_callers_who_cannot_update_the_package(mail_user):
    sysadmin = factories.Sysadmin()
    outsider = factories.User()
    victim_org = factories.Organization()
    other_org = factories.Organization(
        users=[{"name": outsider["name"], "capacity": "admin"}]
    )
    dataset_fields = dict(
        private=False,
        rw_dataset=True,
        title="My dataset",
        wri_data=False,
        technical_notes="http://example.com/technical_notes.pdf",
        connectorType="rest",
        provider="cartodb",
        connectorUrl="https://example.com/api/data",
        authors=[{"name": "Datopian", "email": "datopian@example.com"}],
        maintainers=[{"name": "Datopian", "email": "datopian@example.com"}],
    )
    victim = factories.Dataset(owner_org=victim_org["id"], **dataset_fields)
    other = factories.Dataset(
        owner_org=other_org["id"], name="other-dataset", **dataset_fields
    )
    sysadmin_context = {
        "model": model,
        "session": model.Session,
        "user": sysadmin["name"],
    }
    get_action("pending_dataset_create")(
        sysadmin_context,
        {"package_id": victim["id"], "package_data": victim},
    )

    payload = {
        "id": other["id"],
        "package_id": victim["id"],
        "package_data": {
            **victim,
            "invented_field": "<img src=x onerror=alert(1)>",
        },
    }
    anonymous = {"model": model, "session": model.Session, "user": ""}
    outsider_context = {
        "model": model,
        "session": model.Session,
        "user": outsider["name"],
    }

    with pytest.raises(NotAuthorized):
        get_action("pending_dataset_update")(anonymous, payload)
    with pytest.raises(NotAuthorized):
        get_action("pending_dataset_update")(outsider_context, payload)

    stored = get_action("pending_dataset_show")(
        sysadmin_context, {"package_id": victim["id"]}
    )
    assert "invented_field" not in stored["package_data"]


@mock.patch("ckan.plugins.toolkit.mail_user")
@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_pending_dataset_update_allows_an_org_editor(mail_user):
    editor = factories.User()
    organization = factories.Organization(
        users=[{"name": editor["name"], "capacity": "editor"}]
    )
    dataset = factories.Dataset(
        private=False,
        rw_dataset=True,
        title="My dataset",
        wri_data=False,
        owner_org=organization["id"],
        technical_notes="http://example.com/technical_notes.pdf",
        connectorType="rest",
        provider="cartodb",
        connectorUrl="https://example.com/api/data",
        authors=[{"name": "Datopian", "email": "datopian@example.com"}],
        maintainers=[{"name": "Datopian", "email": "datopian@example.com"}],
    )
    context = {
        "model": model,
        "session": model.Session,
        "user": editor["name"],
    }
    get_action("pending_dataset_create")(
        context,
        {"package_id": dataset["id"], "package_data": dataset},
    )

    updated = dict(dataset)
    updated["title"] = "Editor title"
    result = get_action("pending_dataset_update")(
        context,
        {"package_id": dataset["id"], "package_data": updated},
    )

    assert result["package_data"]["title"] == "Editor title"


@mock.patch("ckan.plugins.toolkit.mail_user")
@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_pending_dataset_update_rejects_an_organization_the_editor_cannot_claim(mail_user):
    sysadmin = factories.Sysadmin()
    editor = factories.User()
    organization = factories.Organization(
        users=[{"name": editor["name"], "capacity": "editor"}]
    )
    destination = factories.Organization(
        users=[{"name": editor["name"], "capacity": "admin"}]
    )
    topic = factories.Group()
    dataset = factories.Dataset(
        private=False,
        rw_dataset=True,
        title="My dataset",
        wri_data=False,
        owner_org=organization["id"],
        technical_notes="http://example.com/technical_notes.pdf",
        connectorType="rest",
        provider="cartodb",
        connectorUrl="https://example.com/api/data",
        authors=[{"name": "Datopian", "email": "datopian@example.com"}],
        maintainers=[{"name": "Datopian", "email": "datopian@example.com"}],
    )
    context = {
        "model": model,
        "session": model.Session,
        "user": editor["name"],
    }
    get_action("pending_dataset_create")(
        context,
        {"package_id": dataset["id"], "package_data": dataset},
    )

    # The edit form sends the current organization id, or its name.
    for same_org in (organization["id"], organization["name"]):
        updated = dict(dataset)
        updated["title"] = "Same organization"
        updated["owner_org"] = same_org
        result = get_action("pending_dataset_update")(
            context,
            {"package_id": dataset["id"], "package_data": updated},
        )
        assert result["package_data"]["title"] == "Same organization"

    # package_owner_org_update is sysadmin-only, including for an admin of the
    # destination. Approval would otherwise apply the transfer with auth ignored.
    for foreign_org in (destination["id"], destination["name"], topic["id"], "missing-org"):
        updated = dict(dataset)
        updated["owner_org"] = foreign_org
        with pytest.raises(NotAuthorized):
            get_action("pending_dataset_update")(
                context,
                {"package_id": dataset["id"], "package_data": updated},
            )

    stored = get_action("pending_dataset_show")(
        {"ignore_auth": True}, {"package_id": dataset["id"]}
    )
    assert stored["package_data"]["owner_org"] == organization["name"]

    moved = dict(dataset)
    moved["owner_org"] = destination["name"]
    result = get_action("pending_dataset_update")(
        {
            "model": model,
            "session": model.Session,
            "user": sysadmin["name"],
        },
        {"package_id": dataset["id"], "package_data": moved},
    )
    assert result["package_data"]["owner_org"] == destination["name"]



@mock.patch("ckan.plugins.toolkit.mail_user")
@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_pending_dataset_update_rejects_groups_the_editor_cannot_manage(mail_user):
    editor = factories.User()
    organization = factories.Organization(
        users=[{"name": editor["name"], "capacity": "editor"}]
    )
    foreign_group = factories.Group()
    dataset = factories.Dataset(
        private=False,
        rw_dataset=True,
        title="My dataset",
        wri_data=False,
        owner_org=organization["id"],
        technical_notes="http://example.com/technical_notes.pdf",
        connectorType="rest",
        provider="cartodb",
        connectorUrl="https://example.com/api/data",
        authors=[{"name": "Datopian", "email": "datopian@example.com"}],
        maintainers=[{"name": "Datopian", "email": "datopian@example.com"}],
    )
    context = {
        "model": model,
        "session": model.Session,
        "user": editor["name"],
    }
    get_action("pending_dataset_create")(
        context,
        {"package_id": dataset["id"], "package_data": dataset},
    )

    updated = dict(dataset)
    updated["groups"] = [{"id": foreign_group["id"]}]
    with pytest.raises(NotAuthorized):
        get_action("pending_dataset_update")(
            context,
            {"package_id": dataset["id"], "package_data": updated},
        )

    stored = get_action("pending_dataset_show")(
        {"ignore_auth": True}, {"package_id": dataset["id"]}
    )
    stored_group_ids = [group.get("id") for group in stored["package_data"].get("groups") or []]
    assert foreign_group["id"] not in stored_group_ids


@mock.patch("ckan.plugins.toolkit.mail_user")
@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_pending_dataset_update_allows_a_group_the_editor_can_manage(mail_user):
    editor = factories.User()
    organization = factories.Organization(
        users=[{"name": editor["name"], "capacity": "editor"}]
    )
    topic = factories.Group(
        users=[{"name": editor["name"], "capacity": "member"}]
    )
    dataset = factories.Dataset(
        private=False,
        rw_dataset=True,
        title="My dataset",
        wri_data=False,
        owner_org=organization["id"],
        technical_notes="http://example.com/technical_notes.pdf",
        connectorType="rest",
        provider="cartodb",
        connectorUrl="https://example.com/api/data",
        authors=[{"name": "Datopian", "email": "datopian@example.com"}],
        maintainers=[{"name": "Datopian", "email": "datopian@example.com"}],
    )
    context = {
        "model": model,
        "session": model.Session,
        "user": editor["name"],
    }
    get_action("pending_dataset_create")(
        context,
        {"package_id": dataset["id"], "package_data": dataset},
    )

    updated = dict(dataset)
    updated["title"] = "Grouped title"
    updated["groups"] = [{"id": topic["id"]}]
    result = get_action("pending_dataset_update")(
        context,
        {"package_id": dataset["id"], "package_data": updated},
    )

    assert result["package_data"]["title"] == "Grouped title"
    assert topic["id"] in [group.get("id") for group in result["package_data"]["groups"]]
    shown = get_action("pending_dataset_show")(
        {"ignore_auth": True}, {"package_id": dataset["id"]}
    )
    shown_groups = shown["package_data"]["groups"]
    assert topic["id"] in [group.get("id") for group in shown_groups]
    assert topic["name"] in [group.get("name") for group in shown_groups]


@mock.patch("ckan.plugins.toolkit.mail_user")
@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_pending_dataset_update_allows_groups_the_dataset_already_has(mail_user):
    sysadmin = factories.Sysadmin()
    editor = factories.User()
    organization = factories.Organization(
        users=[{"name": editor["name"], "capacity": "editor"}]
    )
    existing_topic = factories.Group()
    existing_application = factories.Group(
        type="application", homepage_url="http://example.com"
    )
    foreign_group = factories.Group()
    dataset = factories.Dataset(
        private=False,
        rw_dataset=True,
        title="My dataset",
        wri_data=False,
        owner_org=organization["id"],
        technical_notes="http://example.com/technical_notes.pdf",
        connectorType="rest",
        provider="cartodb",
        connectorUrl="https://example.com/api/data",
        authors=[{"name": "Datopian", "email": "datopian@example.com"}],
        maintainers=[{"name": "Datopian", "email": "datopian@example.com"}],
    )
    sysadmin_context = {
        "model": model,
        "session": model.Session,
        "user": sysadmin["name"],
    }
    for group in (existing_topic, existing_application):
        get_action("member_create")(
            sysadmin_context,
            {
                "id": group["id"],
                "object": dataset["id"],
                "object_type": "package",
                "capacity": "public",
            },
        )
    context = {
        "model": model,
        "session": model.Session,
        "user": editor["name"],
    }
    get_action("pending_dataset_create")(
        context,
        {"package_id": dataset["id"], "package_data": dataset},
    )

    # The dashboard edit form sends every topic and application the dataset
    # already has in groups, including ones the editor is not a member of.
    updated = dict(dataset)
    updated["title"] = "Editor title"
    updated["groups"] = [
        {"id": existing_topic["id"], "name": existing_topic["name"]},
        {"id": existing_application["id"], "name": existing_application["name"]},
    ]
    result = get_action("pending_dataset_update")(
        context,
        {"package_id": dataset["id"], "package_data": updated},
    )

    assert result["package_data"]["title"] == "Editor title"

    updated["groups"].append({"id": foreign_group["id"], "name": foreign_group["name"]})
    with pytest.raises(NotAuthorized):
        get_action("pending_dataset_update")(
            context,
            {"package_id": dataset["id"], "package_data": updated},
        )


@mock.patch("ckan.plugins.toolkit.mail_user")
@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_pending_dataset_update_rejects_a_group_whose_id_and_name_disagree(mail_user):
    editor = factories.User()
    organization = factories.Organization(
        users=[{"name": editor["name"], "capacity": "editor"}]
    )
    topic = factories.Group(
        users=[{"name": editor["name"], "capacity": "member"}]
    )
    foreign_group = factories.Group()
    dataset = factories.Dataset(
        private=False,
        rw_dataset=True,
        title="My dataset",
        wri_data=False,
        owner_org=organization["id"],
        technical_notes="http://example.com/technical_notes.pdf",
        connectorType="rest",
        provider="cartodb",
        connectorUrl="https://example.com/api/data",
        authors=[{"name": "Datopian", "email": "datopian@example.com"}],
        maintainers=[{"name": "Datopian", "email": "datopian@example.com"}],
    )
    context = {
        "model": model,
        "session": model.Session,
        "user": editor["name"],
    }
    get_action("pending_dataset_create")(
        context,
        {"package_id": dataset["id"], "package_data": dataset},
    )

    # The id passes the group check, while pending_dataset_show and approval
    # load whatever name refers to, including another group's id.
    for mismatched in (
        {"id": topic["id"], "name": foreign_group["name"]},
        {"id": topic["id"], "name": foreign_group["id"]},
    ):
        updated = dict(dataset)
        updated["groups"] = [mismatched]
        with pytest.raises(NotAuthorized):
            get_action("pending_dataset_update")(
                context,
                {"package_id": dataset["id"], "package_data": updated},
            )

    stored = get_action("pending_dataset_show")(
        {"ignore_auth": True}, {"package_id": dataset["id"]}
    )
    stored_group_ids = [group.get("id") for group in stored["package_data"].get("groups") or []]
    assert foreign_group["id"] not in stored_group_ids


@mock.patch("ckan.plugins.toolkit.mail_user")
@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_pending_dataset_update_rejects_applications_the_editor_cannot_manage(mail_user):
    editor = factories.User()
    organization = factories.Organization(
        users=[{"name": editor["name"], "capacity": "editor"}]
    )
    foreign_group = factories.Group()
    dataset = factories.Dataset(
        private=False,
        rw_dataset=True,
        title="My dataset",
        wri_data=False,
        owner_org=organization["id"],
        technical_notes="http://example.com/technical_notes.pdf",
        connectorType="rest",
        provider="cartodb",
        connectorUrl="https://example.com/api/data",
        authors=[{"name": "Datopian", "email": "datopian@example.com"}],
        maintainers=[{"name": "Datopian", "email": "datopian@example.com"}],
    )
    context = {
        "model": model,
        "session": model.Session,
        "user": editor["name"],
    }
    get_action("pending_dataset_create")(
        context,
        {"package_id": dataset["id"], "package_data": dataset},
    )

    updated = dict(dataset)
    updated["groups"] = []
    updated["applications"] = [{"id": foreign_group["id"]}]
    with pytest.raises(NotAuthorized):
        get_action("pending_dataset_update")(
            context,
            {"package_id": dataset["id"], "package_data": updated},
        )

    stored = get_action("pending_dataset_show")(
        {"ignore_auth": True}, {"package_id": dataset["id"]}
    )
    stored_application_ids = [
        group.get("id") for group in stored["package_data"].get("applications") or []
    ]
    assert foreign_group["id"] not in stored_application_ids


@mock.patch("ckan.plugins.toolkit.mail_user")
@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_pending_dataset_update_rejects_applications_that_are_not_a_list_of_dicts(mail_user):
    editor = factories.User()
    organization = factories.Organization(
        users=[{"name": editor["name"], "capacity": "editor"}]
    )
    dataset = factories.Dataset(
        private=False,
        rw_dataset=True,
        title="My dataset",
        wri_data=False,
        owner_org=organization["id"],
        technical_notes="http://example.com/technical_notes.pdf",
        connectorType="rest",
        provider="cartodb",
        connectorUrl="https://example.com/api/data",
        authors=[{"name": "Datopian", "email": "datopian@example.com"}],
        maintainers=[{"name": "Datopian", "email": "datopian@example.com"}],
    )
    context = {
        "model": model,
        "session": model.Session,
        "user": editor["name"],
    }
    get_action("pending_dataset_create")(
        context,
        {"package_id": dataset["id"], "package_data": dataset},
    )

    updated = dict(dataset)
    updated["groups"] = []
    updated["title"] = "Should not be stored"
    updated["applications"] = ["not-a-group"]
    with pytest.raises(NotAuthorized):
        get_action("pending_dataset_update")(
            context,
            {"package_id": dataset["id"], "package_data": updated},
        )

    stored = get_action("pending_dataset_show")(
        {"ignore_auth": True}, {"package_id": dataset["id"]}
    )
    assert stored["package_data"]["title"] == "My dataset"


@mock.patch("ckan.plugins.toolkit.mail_user")
@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_pending_dataset_update_allows_an_application_the_editor_can_manage(mail_user):
    editor = factories.User()
    organization = factories.Organization(
        users=[{"name": editor["name"], "capacity": "editor"}]
    )
    application = factories.Group(
        users=[{"name": editor["name"], "capacity": "member"}]
    )
    dataset = factories.Dataset(
        private=False,
        rw_dataset=True,
        title="My dataset",
        wri_data=False,
        owner_org=organization["id"],
        technical_notes="http://example.com/technical_notes.pdf",
        connectorType="rest",
        provider="cartodb",
        connectorUrl="https://example.com/api/data",
        authors=[{"name": "Datopian", "email": "datopian@example.com"}],
        maintainers=[{"name": "Datopian", "email": "datopian@example.com"}],
    )
    context = {
        "model": model,
        "session": model.Session,
        "user": editor["name"],
    }
    get_action("pending_dataset_create")(
        context,
        {"package_id": dataset["id"], "package_data": dataset},
    )

    updated = dict(dataset)
    updated["title"] = "Application title"
    updated["groups"] = []
    updated["applications"] = [{"id": application["id"]}]
    result = get_action("pending_dataset_update")(
        context,
        {"package_id": dataset["id"], "package_data": updated},
    )

    assert result["package_data"]["title"] == "Application title"
    assert application["id"] in [
        group.get("id") for group in result["package_data"]["applications"]
    ]


def _set_package_extra(package_id, key, value):
    extra = (
        model.Session.query(model.PackageExtra)
        .filter_by(package_id=package_id, key=key)
        .first()
    )
    if extra is None:
        model.Session.add(
            model.PackageExtra(package_id=package_id, key=key, value=value)
        )
    else:
        extra.value = value
    model.repo.commit()


@mock.patch("ckan.plugins.toolkit.mail_user")
@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_package_patch_does_not_change_live_metadata_when_pending_update_is_denied(mail_user):
    sysadmin = factories.Sysadmin()
    editor = factories.User()
    organization = factories.Organization(
        users=[{"name": editor["name"], "capacity": "editor"}]
    )
    foreign_group = factories.Group()
    dataset = factories.Dataset(
        private=False,
        rw_dataset=True,
        title="My dataset",
        wri_data=False,
        owner_org=organization["id"],
        visibility_type="public",
        technical_notes="http://example.com/technical_notes.pdf",
        connectorType="rest",
        provider="cartodb",
        connectorUrl="https://example.com/api/data",
        authors=[{"name": "Datopian", "email": "datopian@example.com"}],
        maintainers=[{"name": "Datopian", "email": "datopian@example.com"}],
    )
    stored_pending = dict(dataset)
    # pending_dataset_show resolves each group by name. An id-only group
    # makes that lookup fail, and package_patch then authorizes the live
    # dataset instead of this payload.
    stored_pending["groups"] = [
        {"id": foreign_group["id"], "name": foreign_group["name"]}
    ]
    get_action("pending_dataset_update")(
        {
            "model": model,
            "session": model.Session,
            "user": sysadmin["name"],
            "ignore_auth": True,
        },
        {"package_id": dataset["id"], "package_data": stored_pending},
    )
    _set_package_extra(dataset["id"], "approval_status", "approved")
    _set_package_extra(dataset["id"], "visibility_type", "public")

    with pytest.raises(NotAuthorized):
        get_action("package_patch")(
            {
                "model": model,
                "session": model.Session,
                "user": editor["name"],
            },
            {
                "id": dataset["id"],
                "owner_org": organization["id"],
                "title": "Patched title",
                "technical_notes": dataset["technical_notes"],
                "maintainers": dataset["maintainers"],
            },
        )

    live = get_action("package_show")(
        {"ignore_auth": True}, {"id": dataset["id"]}
    )
    assert live["approval_status"] == "approved"
    assert live["visibility_type"] == "public"


@mock.patch("ckan.plugins.toolkit.mail_user")
@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_package_patch_by_name_locks_and_stores_the_package_uuid(mail_user):
    editor = factories.User()
    organization = factories.Organization(
        users=[{"name": editor["name"], "capacity": "editor"}]
    )
    dataset = factories.Dataset(
        private=False,
        rw_dataset=True,
        title="My dataset",
        wri_data=False,
        owner_org=organization["id"],
        visibility_type="public",
        technical_notes="http://example.com/technical_notes.pdf",
        connectorType="rest",
        provider="cartodb",
        connectorUrl="https://example.com/api/data",
        authors=[{"name": "Datopian", "email": "datopian@example.com"}],
        maintainers=[{"name": "Datopian", "email": "datopian@example.com"}],
    )
    _set_package_extra(dataset["id"], "approval_status", "approved")
    _set_package_extra(dataset["id"], "visibility_type", "public")

    get_action("package_patch")(
        {
            "model": model,
            "session": model.Session,
            "user": editor["name"],
        },
        {
            "id": dataset["name"],
            "owner_org": organization["id"],
            "title": "Named patch",
            "technical_notes": dataset["technical_notes"],
            "maintainers": dataset["maintainers"],
            "visibility_type": "public",
        },
    )

    live = get_action("package_show")({"ignore_auth": True}, {"id": dataset["id"]})
    assert live["approval_status"] == "pending"
    assert live["visibility_type"] == "public"
    stored = get_action("pending_dataset_show")(
        {"ignore_auth": True}, {"package_id": dataset["id"]}
    )
    assert stored["package_id"] == dataset["id"]
    assert stored["package_data"]["title"] == "Named patch"
    assert PendingDatasets.get(dataset["name"]) is None


@mock.patch("ckan.plugins.toolkit.mail_user")
@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_package_patch_does_not_overwrite_visibility_changed_during_the_save(mail_user):
    editor = factories.User()
    organization = factories.Organization(
        users=[{"name": editor["name"], "capacity": "editor"}]
    )
    dataset = factories.Dataset(
        private=False,
        rw_dataset=True,
        title="My dataset",
        wri_data=False,
        owner_org=organization["id"],
        visibility_type="public",
        technical_notes="http://example.com/technical_notes.pdf",
        connectorType="rest",
        provider="cartodb",
        connectorUrl="https://example.com/api/data",
        authors=[{"name": "Datopian", "email": "datopian@example.com"}],
        maintainers=[{"name": "Datopian", "email": "datopian@example.com"}],
    )
    dataset["approval_status"] = "approved"
    dataset["visibility_type"] = "public"
    _set_package_extra(dataset["id"], "approval_status", "approved")
    _set_package_extra(dataset["id"], "visibility_type", "public")
    get_action("pending_dataset_create")(
        {
            "model": model,
            "session": model.Session,
            "user": editor["name"],
            "ignore_auth": True,
        },
        {"package_id": dataset["id"], "package_data": dataset},
    )
    editor_context = {
        "model": model,
        "session": model.Session,
        "user": editor["name"],
    }
    patch = {
        "id": dataset["id"],
        "owner_org": organization["id"],
        "title": "Patched title",
        "technical_notes": dataset["technical_notes"],
        "maintainers": dataset["maintainers"],
    }
    get_action("package_patch")(editor_context, patch)

    live = get_action("package_show")({"ignore_auth": True}, {"id": dataset["id"]})
    assert live["approval_status"] == "pending"
    assert live["visibility_type"] == "public"

    # An approval lands after this request has read the dataset and while its
    # pending save is still running. Recovery must not put the old public
    # snapshot back, and the live write must not mark it pending again.
    _set_package_extra(dataset["id"], "approval_status", "approved")
    _set_package_extra(dataset["id"], "visibility_type", "public")
    original_update = PendingDatasets.update

    def update_and_approve(package_id, package_data):
        result = original_update(package_id, package_data)
        _set_package_extra(package_id, "approval_status", "approved")
        _set_package_extra(package_id, "visibility_type", "private")
        return result

    patch["title"] = "Concurrent title"
    with mock.patch.object(PendingDatasets, "update", update_and_approve):
        get_action("package_patch")(editor_context, patch)

    live = get_action("package_show")({"ignore_auth": True}, {"id": dataset["id"]})
    assert live["approval_status"] == "approved"
    assert live["visibility_type"] == "private"
    stored = get_action("pending_dataset_show")(
        {"ignore_auth": True}, {"package_id": dataset["id"]}
    )
    assert stored["package_data"]["title"] == "Concurrent title"


@mock.patch("ckan.plugins.toolkit.mail_user")
@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_package_patch_keeps_a_later_private_edit_after_an_earlier_public_mark(mail_user):
    editor = factories.User()
    organization = factories.Organization(
        users=[{"name": editor["name"], "capacity": "editor"}]
    )
    dataset = factories.Dataset(
        private=False,
        rw_dataset=True,
        title="My dataset",
        wri_data=False,
        owner_org=organization["id"],
        visibility_type="public",
        technical_notes="http://example.com/technical_notes.pdf",
        connectorType="rest",
        provider="cartodb",
        connectorUrl="https://example.com/api/data",
        authors=[{"name": "Datopian", "email": "datopian@example.com"}],
        maintainers=[{"name": "Datopian", "email": "datopian@example.com"}],
    )
    dataset["approval_status"] = "approved"
    dataset["visibility_type"] = "public"
    _set_package_extra(dataset["id"], "approval_status", "approved")
    _set_package_extra(dataset["id"], "visibility_type", "public")
    get_action("pending_dataset_create")(
        {
            "model": model,
            "session": model.Session,
            "user": editor["name"],
            "ignore_auth": True,
        },
        {"package_id": dataset["id"], "package_data": dataset},
    )
    original_update = PendingDatasets.update

    def update_and_mark_public(package_id, package_data):
        result = original_update(package_id, package_data)
        # The earlier pending save marks the live dataset public before this
        # private payload's metadata update runs.
        _set_package_extra(package_id, "approval_status", "pending")
        _set_package_extra(package_id, "visibility_type", "public")
        return result

    with mock.patch.object(PendingDatasets, "update", update_and_mark_public):
        get_action("package_patch")(
            {
                "model": model,
                "session": model.Session,
                "user": editor["name"],
            },
            {
                "id": dataset["id"],
                "owner_org": organization["id"],
                "title": "Make it private",
                "visibility_type": "private",
                "technical_notes": dataset["technical_notes"],
                "maintainers": dataset["maintainers"],
            },
        )

    live = get_action("package_show")({"ignore_auth": True}, {"id": dataset["id"]})
    assert live["approval_status"] == "pending"
    assert live["visibility_type"] == "private"
    stored = get_action("pending_dataset_show")(
        {"ignore_auth": True}, {"package_id": dataset["id"]}
    )
    assert stored["package_data"]["visibility_type"] == "private"


@mock.patch("ckan.plugins.toolkit.mail_user")
@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_package_patch_publishes_the_latest_saved_visibility(mail_user):
    editor = factories.User()
    organization = factories.Organization(
        users=[{"name": editor["name"], "capacity": "editor"}]
    )
    dataset = factories.Dataset(
        private=False,
        rw_dataset=True,
        title="My dataset",
        wri_data=False,
        owner_org=organization["id"],
        visibility_type="public",
        technical_notes="http://example.com/technical_notes.pdf",
        connectorType="rest",
        provider="cartodb",
        connectorUrl="https://example.com/api/data",
        authors=[{"name": "Datopian", "email": "datopian@example.com"}],
        maintainers=[{"name": "Datopian", "email": "datopian@example.com"}],
    )
    dataset["approval_status"] = "approved"
    dataset["visibility_type"] = "public"
    _set_package_extra(dataset["id"], "approval_status", "approved")
    _set_package_extra(dataset["id"], "visibility_type", "public")
    get_action("pending_dataset_create")(
        {
            "model": model,
            "session": model.Session,
            "user": editor["name"],
            "ignore_auth": True,
        },
        {"package_id": dataset["id"], "package_data": dataset},
    )
    original_update = PendingDatasets.update

    def update_and_replace_with_private(package_id, package_data):
        result = original_update(package_id, package_data)
        later = dict(package_data)
        later["visibility_type"] = "private"
        later["title"] = "Later private"
        original_update(package_id, later)
        return result

    with mock.patch.object(PendingDatasets, "update", update_and_replace_with_private):
        get_action("package_patch")(
            {
                "model": model,
                "session": model.Session,
                "user": editor["name"],
            },
            {
                "id": dataset["id"],
                "owner_org": organization["id"],
                "title": "Still public",
                "visibility_type": "public",
                "technical_notes": dataset["technical_notes"],
                "maintainers": dataset["maintainers"],
            },
        )

    live = get_action("package_show")({"ignore_auth": True}, {"id": dataset["id"]})
    assert live["approval_status"] == "pending"
    assert live["visibility_type"] == "private"
    stored = get_action("pending_dataset_show")(
        {"ignore_auth": True}, {"package_id": dataset["id"]}
    )
    assert stored["package_data"]["title"] == "Later private"
    assert stored["package_data"]["visibility_type"] == "private"


def _patch_visibility(editor, organization, dataset, visibility):
    return get_action("package_patch")(
        {
            "model": model,
            "session": model.Session,
            "user": editor["name"],
        },
        {
            "id": dataset["id"],
            "owner_org": organization["id"],
            "title": "Visibility change",
            "visibility_type": visibility,
            "technical_notes": dataset["technical_notes"],
            "maintainers": dataset["maintainers"],
        },
    )


@mock.patch("ckan.plugins.toolkit.mail_user")
@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_package_patch_retries_visibility_reindex_then_succeeds(mail_user):
    editor = factories.User()
    organization = factories.Organization(
        users=[{"name": editor["name"], "capacity": "editor"}]
    )
    dataset = _approved_dataset(organization["id"])
    get_action("pending_dataset_create")(
        {
            "model": model,
            "session": model.Session,
            "user": editor["name"],
            "ignore_auth": True,
        },
        {"package_id": dataset["id"], "package_data": dataset},
    )
    package_index = mock.Mock()
    package_index.index_package.side_effect = [SearchIndexError("solr down"), None]

    with mock.patch(
        "ckanext.wri.logic.action.update.index_for", return_value=package_index
    ):
        _patch_visibility(editor, organization, dataset, "private")

    assert package_index.index_package.call_count == 2
    package_index.delete_package.assert_not_called()
    live = get_action("package_show")({"ignore_auth": True}, {"id": dataset["id"]})
    assert live["approval_status"] == "pending"
    assert live["visibility_type"] == "private"


@mock.patch("ckan.plugins.toolkit.mail_user")
@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_package_patch_hides_the_dataset_when_visibility_reindex_fails(mail_user):
    editor = factories.User()
    organization = factories.Organization(
        users=[{"name": editor["name"], "capacity": "editor"}]
    )
    dataset = _approved_dataset(organization["id"])
    get_action("pending_dataset_create")(
        {
            "model": model,
            "session": model.Session,
            "user": editor["name"],
            "ignore_auth": True,
        },
        {"package_id": dataset["id"], "package_data": dataset},
    )
    package_index = mock.Mock()
    package_index.index_package.side_effect = SearchIndexError("solr down")

    with mock.patch(
        "ckanext.wri.logic.action.update.index_for", return_value=package_index
    ):
        with pytest.raises(SearchIndexError):
            _patch_visibility(editor, organization, dataset, "private")

    assert package_index.index_package.call_count == 3
    package_index.delete_package.assert_called_once_with({"id": dataset["id"]})
    package_index.commit.assert_called_once_with()
    live = get_action("package_show")({"ignore_auth": True}, {"id": dataset["id"]})
    assert live["approval_status"] == "pending"
    assert live["visibility_type"] == "private"


@mock.patch("ckan.plugins.toolkit.mail_user")
@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_package_patch_does_not_index_a_stale_public_snapshot(mail_user):
    editor = factories.User()
    organization = factories.Organization(
        users=[{"name": editor["name"], "capacity": "editor"}]
    )
    dataset = _approved_dataset(organization["id"])
    get_action("pending_dataset_create")(
        {
            "model": model,
            "session": model.Session,
            "user": editor["name"],
            "ignore_auth": True,
        },
        {"package_id": dataset["id"], "package_data": dataset},
    )
    indexed = []

    def index_package(package_dict):
        indexed.append(package_dict.get("visibility_type"))
        # A later private save commits and indexes while this public snapshot
        # is being published. Returning success here would leave that private
        # document overwritten.
        if len(indexed) == 1:
            _set_package_extra(dataset["id"], "visibility_type", "private")

    package_index = mock.Mock()
    package_index.index_package.side_effect = index_package

    with mock.patch(
        "ckanext.wri.logic.action.update.index_for", return_value=package_index
    ):
        _patch_visibility(editor, organization, dataset, "public")

    assert indexed[-1] == "private"
    package_index.delete_package.assert_not_called()
    live = get_action("package_show")({"ignore_auth": True}, {"id": dataset["id"]})
    assert live["visibility_type"] == "private"


@mock.patch("ckan.plugins.toolkit.mail_user")
@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_package_patch_does_not_confirm_a_public_index_from_a_cached_session(mail_user):
    editor = factories.User()
    organization = factories.Organization(
        users=[{"name": editor["name"], "capacity": "editor"}]
    )
    dataset = _approved_dataset(organization["id"])
    get_action("pending_dataset_create")(
        {
            "model": model,
            "session": model.Session,
            "user": editor["name"],
            "ignore_auth": True,
        },
        {"package_id": dataset["id"], "package_data": dataset},
    )
    indexed = []

    def index_package(package_dict):
        indexed.append(package_dict)
        if len(indexed) != 1:
            return
        # Another database session commits while this one still holds the
        # package row. expire_on_commit is off, and the lock query selects
        # only the package id, so nothing refreshes that cache.
        other = model.meta.create_local_session()
        try:
            other.execute(
                text(
                    "UPDATE package_extra SET value = 'private' "
                    "WHERE package_id = :id AND key = 'visibility_type'"
                ),
                {"id": dataset["id"]},
            )
            other.execute(
                text(
                    "UPDATE package SET metadata_modified = '2000-01-01 00:00:00' "
                    "WHERE id = :id"
                ),
                {"id": dataset["id"]},
            )
            other.commit()
        finally:
            other.close()
        cached = model.Session.query(model.Package).get(dataset["id"])
        assert cached.metadata_modified.year != 2000

    package_index = mock.Mock()
    package_index.index_package.side_effect = index_package

    with mock.patch(
        "ckanext.wri.logic.action.update.index_for", return_value=package_index
    ):
        _patch_visibility(editor, organization, dataset, "public")

    assert indexed[0]["visibility_type"] == "public"
    assert indexed[-1]["visibility_type"] == "private"
    assert indexed[-1]["metadata_modified"].startswith("2000-01-01")
    package_index.delete_package.assert_not_called()


def _draft_is_set(value):
    return value is True or str(value).strip().lower() == "true"


@mock.patch("ckan.plugins.toolkit.mail_user")
@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_package_patch_does_not_confirm_a_public_index_after_the_dataset_becomes_a_draft(mail_user):
    editor = factories.User()
    organization = factories.Organization(
        users=[{"name": editor["name"], "capacity": "editor"}]
    )
    dataset = _approved_dataset(organization["id"])
    get_action("pending_dataset_create")(
        {
            "model": model,
            "session": model.Session,
            "user": editor["name"],
            "ignore_auth": True,
        },
        {"package_id": dataset["id"], "package_data": dataset},
    )
    indexed = []

    def index_package(package_dict):
        indexed.append(package_dict)
        if len(indexed) != 1:
            return
        # Visibility stays public. Search stops treating the dataset as
        # public once it is a draft, so confirming on visibility alone
        # would leave the earlier public document searchable.
        other = model.meta.create_local_session()
        try:
            updated = other.execute(
                text(
                    "UPDATE package_extra SET value = 'true' "
                    "WHERE package_id = :id AND key = 'draft'"
                ),
                {"id": dataset["id"]},
            )
            if updated.rowcount == 0:
                other.execute(
                    text(
                        "INSERT INTO package_extra "
                        "(id, package_id, key, value, state) "
                        "VALUES (:extra_id, :id, 'draft', 'true', 'active')"
                    ),
                    {
                        "extra_id": model.types.make_uuid(),
                        "id": dataset["id"],
                    },
                )
            other.commit()
        finally:
            other.close()

    package_index = mock.Mock()
    package_index.index_package.side_effect = index_package

    with mock.patch(
        "ckanext.wri.logic.action.update.index_for", return_value=package_index
    ):
        _patch_visibility(editor, organization, dataset, "public")

    assert not _draft_is_set(indexed[0].get("draft"))
    assert _draft_is_set(indexed[-1].get("draft"))
    assert indexed[-1]["visibility_type"] == "public"
    package_index.delete_package.assert_not_called()


@mock.patch("ckan.plugins.toolkit.mail_user")
@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_package_patch_hides_a_dataset_when_a_stale_public_republish_fails(mail_user):
    editor = factories.User()
    organization = factories.Organization(
        users=[{"name": editor["name"], "capacity": "editor"}]
    )
    dataset = _approved_dataset(organization["id"])
    get_action("pending_dataset_create")(
        {
            "model": model,
            "session": model.Session,
            "user": editor["name"],
            "ignore_auth": True,
        },
        {"package_id": dataset["id"], "package_data": dataset},
    )
    indexed = []

    def index_package(package_dict):
        indexed.append(package_dict.get("visibility_type"))
        # The public snapshot overwrites a newer private document, then
        # putting that private document back fails.
        if len(indexed) == 1:
            _set_package_extra(dataset["id"], "visibility_type", "private")
            return
        raise SearchIndexError("solr down")

    package_index = mock.Mock()
    package_index.index_package.side_effect = index_package

    with mock.patch(
        "ckanext.wri.logic.action.update.index_for", return_value=package_index
    ):
        with pytest.raises(SearchIndexError) as excinfo:
            _patch_visibility(editor, organization, dataset, "public")

    assert indexed[0] == "public"
    assert indexed[-1] == "private"
    assert "removed from search" in str(excinfo.value)
    package_index.delete_package.assert_called_once_with({"id": dataset["id"]})
    package_index.commit.assert_called_once_with()
    live = get_action("package_show")({"ignore_auth": True}, {"id": dataset["id"]})
    assert live["visibility_type"] == "private"


@mock.patch("ckan.plugins.toolkit.mail_user")
@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_package_patch_rejects_an_unknown_visibility_without_changing_the_dataset(mail_user):
    editor = factories.User()
    organization = factories.Organization(
        users=[{"name": editor["name"], "capacity": "editor"}]
    )
    dataset = _approved_dataset(organization["id"])
    # Creating a public dataset leaves its pending row behind. This test is
    # about the rejected patch, so that row has to be gone first.
    PendingDatasets.delete(dataset["id"])

    with pytest.raises(ValidationError) as excinfo:
        get_action("package_patch")(
            {
                "model": model,
                "session": model.Session,
                "user": editor["name"],
            },
            {
                "id": dataset["id"],
                "owner_org": organization["id"],
                "title": "Bad visibility",
                "visibility_type": "not-a-valid-visibility",
                "technical_notes": dataset["technical_notes"],
                "maintainers": dataset["maintainers"],
            },
        )

    assert "visibility_type" in excinfo.value.error_dict
    live = get_action("package_show")({"ignore_auth": True}, {"id": dataset["id"]})
    assert live["approval_status"] == "approved"
    assert live["visibility_type"] == "public"
    assert PendingDatasets.get(dataset["id"]) is None


def _dataset_on_private_organization():
    editor = factories.User()
    organization = factories.Organization(
        users=[{"name": editor["name"], "capacity": "editor"}]
    )
    # The private-organization rule reads this extra. organization_patch skips
    # the scheming validators that would store it, and the test schema does
    # not load the organization schema that copies it onto organization_show.
    model.Session.add(
        model.GroupExtra(
            group_id=organization["id"],
            key="visibility",
            value="private",
        )
    )
    model.repo.commit()
    dataset = factories.Dataset(
        private=False,
        rw_dataset=True,
        title="My dataset",
        wri_data=False,
        owner_org=organization["id"],
        visibility_type="private",
        technical_notes="http://example.com/technical_notes.pdf",
        connectorType="rest",
        provider="cartodb",
        connectorUrl="https://example.com/api/data",
        authors=[{"name": "Datopian", "email": "datopian@example.com"}],
        maintainers=[{"name": "Datopian", "email": "datopian@example.com"}],
    )
    PendingDatasets.delete(dataset["id"])
    return editor, organization, dataset


def _assert_private_dataset_was_not_published(dataset):
    live = get_action("package_show")({"ignore_auth": True}, {"id": dataset["id"]})
    assert live["title"] == "My dataset"
    assert live["visibility_type"] == "private"
    assert live["approval_status"] != "pending"
    assert PendingDatasets.get(dataset["id"]) is None


@mock.patch("ckan.plugins.toolkit.mail_user")
@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_package_patch_rejects_a_public_visibility_object_on_a_private_organization(
    mail_user,
):
    editor, organization, dataset = _dataset_on_private_organization()

    with pytest.raises(ValidationError) as excinfo:
        get_action("package_patch")(
            {
                "model": model,
                "session": model.Session,
                "user": editor["name"],
            },
            {
                "id": dataset["id"],
                "owner_org": organization["id"],
                "title": "Now public",
                "visibility_type": {"value": "public"},
                "technical_notes": dataset["technical_notes"],
                "maintainers": dataset["maintainers"],
            },
        )

    assert "private visibility" in str(excinfo.value.error_dict)
    _assert_private_dataset_was_not_published(dataset)


@mock.patch("ckan.plugins.toolkit.mail_user")
@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_package_patch_rejects_public_visibility_when_the_organization_is_sent_as_team(
    mail_user,
):
    editor, organization, dataset = _dataset_on_private_organization()

    with pytest.raises(ValidationError) as excinfo:
        get_action("package_patch")(
            {
                "model": model,
                "session": model.Session,
                "user": editor["name"],
            },
            {
                "id": dataset["id"],
                "team": organization["id"],
                "title": "Now public",
                "visibility_type": "public",
                "technical_notes": dataset["technical_notes"],
                "maintainers": dataset["maintainers"],
            },
        )

    assert "private visibility" in str(excinfo.value.error_dict)
    _assert_private_dataset_was_not_published(dataset)


@mock.patch("ckan.plugins.toolkit.mail_user")
@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_package_patch_does_not_mark_pending_after_approval_consumes_the_row(mail_user):
    editor = factories.User()
    organization = factories.Organization(
        users=[{"name": editor["name"], "capacity": "editor"}]
    )
    dataset = factories.Dataset(
        private=False,
        rw_dataset=True,
        title="My dataset",
        wri_data=False,
        owner_org=organization["id"],
        visibility_type="public",
        technical_notes="http://example.com/technical_notes.pdf",
        connectorType="rest",
        provider="cartodb",
        connectorUrl="https://example.com/api/data",
        authors=[{"name": "Datopian", "email": "datopian@example.com"}],
        maintainers=[{"name": "Datopian", "email": "datopian@example.com"}],
    )
    dataset["approval_status"] = "approved"
    dataset["visibility_type"] = "public"
    _set_package_extra(dataset["id"], "approval_status", "approved")
    _set_package_extra(dataset["id"], "visibility_type", "public")
    get_action("pending_dataset_create")(
        {
            "model": model,
            "session": model.Session,
            "user": editor["name"],
            "ignore_auth": True,
        },
        {"package_id": dataset["id"], "package_data": dataset},
    )
    original_update = PendingDatasets.update

    def update_and_consume(package_id, package_data):
        result = original_update(package_id, package_data)
        # Approval applies the row and deletes it without changing the live
        # status or visibility, then advances the revision those fields hide.
        PendingDatasets.delete(package_id)
        package = model.Package.get(package_id)
        plugin_data = dict(package.plugin_data or {})
        plugin_data["approval_revision"] = 1
        package.plugin_data = plugin_data
        model.repo.commit()
        return result

    with mock.patch.object(PendingDatasets, "update", update_and_consume):
        with pytest.raises(ValidationError) as excinfo:
            get_action("package_patch")(
                {
                    "model": model,
                    "session": model.Session,
                    "user": editor["name"],
                },
                {
                    "id": dataset["id"],
                    "owner_org": organization["id"],
                    "title": "Approved during save",
                    "technical_notes": dataset["technical_notes"],
                    "maintainers": dataset["maintainers"],
                },
            )

    assert "Save it again" in str(excinfo.value)
    live = get_action("package_show")({"ignore_auth": True}, {"id": dataset["id"]})
    assert live["approval_status"] == "approved"
    assert live["visibility_type"] == "public"
    assert PendingDatasets.get(dataset["id"]) is None


@mock.patch("ckan.plugins.toolkit.mail_user")
@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_package_patch_keeps_visibility_from_a_private_save_it_read_too_early(mail_user):
    editor = factories.User()
    organization = factories.Organization(
        users=[{"name": editor["name"], "capacity": "editor"}]
    )
    dataset = _approved_dataset(organization["id"])
    get_action("pending_dataset_create")(
        {
            "model": model,
            "session": model.Session,
            "user": editor["name"],
            "ignore_auth": True,
        },
        {"package_id": dataset["id"], "package_data": dataset},
    )
    from ckanext.wri.logic.action import update as dataset_update

    original_lock = dataset_update._lock_dataset_row
    saved = {"done": False}

    def lock_after_private_save(package_id):
        # The private save commits before this request re-reads the pending
        # row. This patch does not send visibility_type.
        if package_id == dataset["id"] and not saved["done"]:
            saved["done"] = True
            current = PendingDatasets.get(package_id)
            payload = dict(current["package_data"])
            payload["visibility_type"] = "private"
            payload["title"] = "Private save"
            PendingDatasets.update(package_id, payload)
            _set_package_extra(package_id, "approval_status", "pending")
            _set_package_extra(package_id, "visibility_type", "private")
        return original_lock(package_id)

    with mock.patch.object(
        dataset_update, "_lock_dataset_row", lock_after_private_save
    ):
        get_action("package_patch")(
            {
                "model": model,
                "session": model.Session,
                "user": editor["name"],
            },
            {
                "id": dataset["id"],
                "owner_org": organization["id"],
                "title": "Public edit",
                "technical_notes": dataset["technical_notes"],
                "maintainers": dataset["maintainers"],
            },
        )

    live = get_action("package_show")({"ignore_auth": True}, {"id": dataset["id"]})
    assert live["approval_status"] == "pending"
    assert live["visibility_type"] == "private"
    stored = get_action("pending_dataset_show")(
        {"ignore_auth": True}, {"package_id": dataset["id"]}
    )
    assert stored["package_data"]["title"] == "Public edit"
    assert stored["package_data"]["visibility_type"] == "private"


@mock.patch("ckan.plugins.toolkit.mail_user")
@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_package_patch_keeps_a_direct_visibility_change_while_pending(mail_user):
    editor = factories.User()
    sysadmin = factories.Sysadmin()
    organization = factories.Organization(
        users=[{"name": editor["name"], "capacity": "editor"}]
    )
    dataset = _approved_dataset(organization["id"])
    _set_package_extra(dataset["id"], "approval_status", "pending")
    dataset["approval_status"] = "pending"
    get_action("pending_dataset_create")(
        {
            "model": model,
            "session": model.Session,
            "user": editor["name"],
            "ignore_auth": True,
        },
        {"package_id": dataset["id"], "package_data": dataset},
    )
    original_update = PendingDatasets.update

    def update_and_make_private(package_id, package_data):
        result = original_update(package_id, package_data)
        # An admin changes live visibility directly. The dataset stays pending.
        get_action("old_package_patch")(
            {
                "model": model,
                "session": model.Session,
                "user": sysadmin["name"],
                "ignore_auth": True,
            },
            {"id": package_id, "visibility_type": "private"},
        )
        return result

    with mock.patch.object(PendingDatasets, "update", update_and_make_private):
        get_action("package_patch")(
            {
                "model": model,
                "session": model.Session,
                "user": editor["name"],
            },
            {
                "id": dataset["id"],
                "owner_org": organization["id"],
                "title": "Still editing",
                "visibility_type": "public",
                "technical_notes": dataset["technical_notes"],
                "maintainers": dataset["maintainers"],
            },
        )

    live = get_action("package_show")({"ignore_auth": True}, {"id": dataset["id"]})
    assert live["approval_status"] == "pending"
    assert live["visibility_type"] == "private"
    stored = get_action("pending_dataset_show")(
        {"ignore_auth": True}, {"package_id": dataset["id"]}
    )
    assert stored["package_data"]["title"] == "Still editing"
    assert stored["package_data"]["visibility_type"] == "private"


@mock.patch("ckan.plugins.toolkit.mail_user")
@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_package_patch_keeps_an_explicit_private_save_after_a_public_pending_save(mail_user):
    editor = factories.User()
    organization = factories.Organization(
        users=[{"name": editor["name"], "capacity": "editor"}]
    )
    dataset = _approved_dataset(organization["id"])
    _set_package_extra(dataset["id"], "visibility_type", "private")
    dataset["visibility_type"] = "private"
    get_action("pending_dataset_create")(
        {
            "model": model,
            "session": model.Session,
            "user": editor["name"],
            "ignore_auth": True,
        },
        {"package_id": dataset["id"], "package_data": dataset},
    )
    original_update = PendingDatasets.update

    def update_after_public_pending_save(package_id, package_data):
        result = original_update(package_id, package_data)
        # B already finished a public pending save: the live extra and the
        # visibility that save recorded are both public.
        _set_package_extra(package_id, "approval_status", "pending")
        _set_package_extra(package_id, "visibility_type", "public")
        package = model.Package.get(package_id)
        plugin_data = dict(package.plugin_data or {})
        plugin_data["pending_applied_visibility"] = "public"
        package.plugin_data = plugin_data
        model.repo.commit()
        return result

    with mock.patch.object(PendingDatasets, "update", update_after_public_pending_save):
        get_action("package_patch")(
            {
                "model": model,
                "session": model.Session,
                "user": editor["name"],
            },
            {
                "id": dataset["id"],
                "owner_org": organization["id"],
                "title": "Keep it private",
                "visibility_type": "private",
                "technical_notes": dataset["technical_notes"],
                "maintainers": dataset["maintainers"],
            },
        )

    live = get_action("package_show")({"ignore_auth": True}, {"id": dataset["id"]})
    assert live["approval_status"] == "pending"
    assert live["visibility_type"] == "private"
    stored = get_action("pending_dataset_show")(
        {"ignore_auth": True}, {"package_id": dataset["id"]}
    )
    assert stored["package_data"]["visibility_type"] == "private"


@mock.patch("ckan.plugins.toolkit.mail_user")
@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_package_patch_keeps_a_direct_visibility_change_after_a_pending_save(mail_user):
    editor = factories.User()
    sysadmin = factories.Sysadmin()
    organization = factories.Organization(
        users=[{"name": editor["name"], "capacity": "editor"}]
    )
    dataset = _approved_dataset(organization["id"])
    _set_package_extra(dataset["id"], "approval_status", "pending")
    dataset["approval_status"] = "pending"
    package = model.Package.get(dataset["id"])
    plugin_data = dict(package.plugin_data or {})
    plugin_data["pending_applied_visibility"] = "public"
    package.plugin_data = plugin_data
    model.repo.commit()
    get_action("pending_dataset_create")(
        {
            "model": model,
            "session": model.Session,
            "user": editor["name"],
            "ignore_auth": True,
        },
        {"package_id": dataset["id"], "package_data": dataset},
    )
    original_update = PendingDatasets.update

    def update_and_make_private(package_id, package_data):
        result = original_update(package_id, package_data)
        get_action("old_package_patch")(
            {
                "model": model,
                "session": model.Session,
                "user": sysadmin["name"],
                "ignore_auth": True,
            },
            {"id": package_id, "visibility_type": "private"},
        )
        package = model.Package.get(package_id)
        assert (package.plugin_data or {}).get("pending_applied_visibility") == "public"
        return result

    with mock.patch.object(PendingDatasets, "update", update_and_make_private):
        get_action("package_patch")(
            {
                "model": model,
                "session": model.Session,
                "user": editor["name"],
            },
            {
                "id": dataset["id"],
                "owner_org": organization["id"],
                "title": "Still editing",
                "visibility_type": "public",
                "technical_notes": dataset["technical_notes"],
                "maintainers": dataset["maintainers"],
            },
        )

    live = get_action("package_show")({"ignore_auth": True}, {"id": dataset["id"]})
    assert live["approval_status"] == "pending"
    assert live["visibility_type"] == "private"
    stored = get_action("pending_dataset_show")(
        {"ignore_auth": True}, {"package_id": dataset["id"]}
    )
    assert stored["package_data"]["visibility_type"] == "private"


def _approval_context(user_name):
    return {
        "model": model,
        "session": model.Session,
        "user": user_name,
        "ignore_auth": True,
    }


@mock.patch("ckan.plugins.toolkit.mail_user")
@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_pending_save_is_rejected_while_approval_holds_the_revision(mail_user):
    sysadmin = factories.Sysadmin()
    organization = factories.Organization()
    dataset = _approved_dataset(organization["id"])
    context = _approval_context(sysadmin["name"])
    get_action("pending_dataset_create")(
        context, {"package_id": dataset["id"], "package_data": dataset}
    )
    shown = get_action("pending_dataset_show")(
        context, {"package_id": dataset["id"]}
    )
    reserved = get_action("reserve_pending_approval")(
        context,
        {
            "dataset_id": dataset["id"],
            "pending_last_modified": shown["last_modified"],
            "pending_row_present": True,
        },
    )
    edited = dict(dataset)
    edited["title"] = "Saved during approval"
    with pytest.raises(ValidationError) as create_exc:
        get_action("pending_dataset_create")(
            context, {"package_id": dataset["id"], "package_data": edited}
        )
    assert "being approved" in str(create_exc.value)
    with pytest.raises(ValidationError) as excinfo:
        get_action("pending_dataset_update")(
            context, {"package_id": dataset["id"], "package_data": edited}
        )
    assert "being approved" in str(excinfo.value)
    stored = get_action("pending_dataset_show")(
        context, {"package_id": dataset["id"]}
    )
    assert stored["package_data"]["title"] == "My dataset"

    get_action("release_pending_approval")(
        context,
        {
            "dataset_id": dataset["id"],
            "approval_reservation_token": reserved["token"],
        },
    )
    edited["title"] = "Saved after approval"
    result = get_action("pending_dataset_update")(
        context, {"package_id": dataset["id"], "package_data": edited}
    )
    assert result["package_data"]["title"] == "Saved after approval"


@mock.patch("ckan.plugins.toolkit.mail_user")
@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_a_second_approval_cannot_clear_the_first_reservation(mail_user):
    sysadmin = factories.Sysadmin()
    organization = factories.Organization()
    dataset = _approved_dataset(organization["id"])
    context = _approval_context(sysadmin["name"])
    get_action("pending_dataset_create")(
        context, {"package_id": dataset["id"], "package_data": dataset}
    )
    shown = get_action("pending_dataset_show")(
        context, {"package_id": dataset["id"]}
    )
    reserved = get_action("reserve_pending_approval")(
        context,
        {
            "dataset_id": dataset["id"],
            "pending_last_modified": shown["last_modified"],
            "pending_row_present": True,
        },
    )
    with pytest.raises(ValidationError) as excinfo:
        get_action("reserve_pending_approval")(
            context,
            {
                "dataset_id": dataset["id"],
                "pending_last_modified": shown["last_modified"],
                "pending_row_present": True,
            },
        )
    assert "already being approved" in str(excinfo.value)

    get_action("release_pending_approval")(
        context,
        {
            "dataset_id": dataset["id"],
            "approval_reservation_token": "someone-else",
        },
    )
    edited = dict(dataset)
    edited["title"] = "Saved during the other approval"
    with pytest.raises(ValidationError) as still_held:
        get_action("pending_dataset_update")(
            context, {"package_id": dataset["id"], "package_data": edited}
        )
    assert "being approved" in str(still_held.value)

    get_action("release_pending_approval")(
        context,
        {
            "dataset_id": dataset["id"],
            "approval_reservation_token": reserved["token"],
        },
    )
    edited["title"] = "Saved after the first approval"
    result = get_action("pending_dataset_update")(
        context, {"package_id": dataset["id"], "package_data": edited}
    )
    assert result["package_data"]["title"] == "Saved after the first approval"


@mock.patch("ckan.plugins.toolkit.mail_user")
@pytest.mark.ckan_config("ckan.auth.allow_dataset_collaborators", True)
@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_reserve_pending_approval_uses_the_stored_visibility(mail_user):
    sysadmin = factories.Sysadmin()
    creator = factories.User()
    collaborator = factories.User()
    stranger = factories.User()
    organization = factories.Organization()
    private_dataset = factories.Dataset(
        private=True,
        rw_dataset=True,
        title="Private dataset",
        wri_data=False,
        owner_org=organization["id"],
        visibility_type="private",
        technical_notes="http://example.com/technical_notes.pdf",
        connectorType="rest",
        provider="cartodb",
        connectorUrl="https://example.com/api/data",
        authors=[{"name": "Datopian", "email": "datopian@example.com"}],
        maintainers=[{"name": "Datopian", "email": "datopian@example.com"}],
    )
    draft_dataset = factories.Dataset(
        private=True,
        rw_dataset=True,
        title="Draft dataset",
        wri_data=False,
        owner_org=organization["id"],
        visibility_type="draft",
        technical_notes="http://example.com/technical_notes.pdf",
        connectorType="rest",
        provider="cartodb",
        connectorUrl="https://example.com/api/data",
        authors=[{"name": "Datopian", "email": "datopian@example.com"}],
        maintainers=[{"name": "Datopian", "email": "datopian@example.com"}],
    )
    created = model.Package.get(private_dataset["id"])
    created.creator_user_id = creator["id"]
    model.repo.commit()
    _set_package_extra(private_dataset["id"], "visibility_type", "private")
    _set_package_extra(draft_dataset["id"], "visibility_type", "draft")
    sysadmin_context = _approval_context(sysadmin["name"])
    get_action("package_collaborator_create")(
        sysadmin_context,
        {
            "id": draft_dataset["id"],
            "user_id": collaborator["id"],
            "capacity": "editor",
        },
    )
    for dataset in (private_dataset, draft_dataset):
        get_action("pending_dataset_create")(
            sysadmin_context,
            {"package_id": dataset["id"], "package_data": dataset},
        )

    creator_context = {
        "model": model,
        "session": model.Session,
        "user": creator["name"],
    }
    shown = get_action("pending_dataset_show")(
        sysadmin_context, {"package_id": private_dataset["id"]}
    )
    reserved = get_action("reserve_pending_approval")(
        creator_context,
        {
            "dataset_id": private_dataset["id"],
            "pending_last_modified": shown["last_modified"],
            "pending_row_present": True,
        },
    )
    get_action("release_pending_approval")(
        creator_context,
        {
            "dataset_id": private_dataset["id"],
            "approval_reservation_token": reserved["token"],
        },
    )

    shown = get_action("pending_dataset_show")(
        sysadmin_context, {"package_id": draft_dataset["id"]}
    )
    collaborator_context = {
        "model": model,
        "session": model.Session,
        "user": collaborator["name"],
    }
    reserved = get_action("reserve_pending_approval")(
        collaborator_context,
        {
            "dataset_id": draft_dataset["id"],
            "pending_last_modified": shown["last_modified"],
            "pending_row_present": True,
        },
    )
    get_action("release_pending_approval")(
        collaborator_context,
        {
            "dataset_id": draft_dataset["id"],
            "approval_reservation_token": reserved["token"],
        },
    )

    with pytest.raises(NotAuthorized):
        get_action("reserve_pending_approval")(
            {"model": model, "session": model.Session, "user": stranger["name"]},
            {
                "dataset_id": private_dataset["id"],
                "pending_last_modified": shown["last_modified"],
                "pending_row_present": True,
            },
        )


@mock.patch("ckan.plugins.toolkit.mail_user")
@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_a_failed_approval_does_not_commit_flushed_package_changes(mail_user):
    import ckan.plugins.toolkit as tk

    sysadmin = factories.Sysadmin()
    organization = factories.Organization()
    dataset = _approved_dataset(organization["id"])
    context = _approval_context(sysadmin["name"])
    get_action("pending_dataset_create")(
        context, {"package_id": dataset["id"], "package_data": dataset}
    )
    real_get_action = tk.get_action

    def failing_get_action(name):
        if name != "package_update":
            return real_get_action(name)

        def fail(context, data_dict):
            package = model.Package.get(dataset["id"])
            package.title = "Uncommitted approval"
            model.Session.flush()
            raise ValidationError({"message": "upload failed"})

        return fail

    with mock.patch("ckan.plugins.toolkit.get_action", side_effect=failing_get_action):
        with pytest.raises(ValidationError):
            get_action("approve_pending_dataset")(
                context, {"dataset_id": dataset["id"]}
            )

    live = get_action("package_show")(context, {"id": dataset["id"]})
    assert live["title"] == "My dataset"
    edited = dict(dataset)
    edited["title"] = "Saved after the failed approval"
    result = get_action("pending_dataset_update")(
        context, {"package_id": dataset["id"], "package_data": edited}
    )
    assert result["package_data"]["title"] == "Saved after the failed approval"


def _layer_pending_dataset(organization_id):
    dataset = _approved_dataset(organization_id)
    dataset["resources"] = [
        {
            "id": "layer-resource",
            "layerObjRaw": {"name": "layer"},
            "format": "Layer",
            "name": "layer",
        }
    ]
    return dataset


def _store_layer_pending_dataset(dataset):
    # package_create already stored a pending row. Replace its payload without
    # the resource indexer, which rejects a layer that has no resource id.
    pending = (
        model.Session.query(PendingDatasets)
        .filter(PendingDatasets.package_id == dataset["id"])
        .one()
    )
    pending.package_data = dataset
    model.repo.commit()


def _failing_package_update(dataset_id, commit_revision):
    import ckan.plugins.toolkit as tk

    real_get_action = tk.get_action

    def failing_get_action(name):
        if name != "package_update":
            return real_get_action(name)

        def fail(context, data_dict):
            if commit_revision:
                package = model.Package.get(dataset_id)
                plugin_data = dict(package.plugin_data or {})
                plugin_data["approval_revision"] = (
                    int(plugin_data.get("approval_revision") or 0) + 1
                )
                package.plugin_data = plugin_data
                model.repo.commit()
            raise ValidationError({"message": "approval failed"})

        return fail

    return failing_get_action


def test_resource_watch_delete_reports_an_http_error():
    import requests
    from ckanext.wri.logic.action.rw_helpers import (
        delete_dataset_rw,
        delete_layer_rw,
    )

    response = mock.Mock()
    response.raise_for_status.side_effect = requests.HTTPError("cleanup failed")
    with mock.patch(
        "ckanext.wri.logic.action.rw_helpers.requests.delete",
        return_value=response,
    ) as delete:
        with pytest.raises(requests.HTTPError):
            delete_layer_rw(
                {"url": "https://api.resourcewatch.org/v1/dataset/rw/layer/1"}
            )
        with pytest.raises(requests.HTTPError):
            delete_dataset_rw("rw")
    assert delete.call_count == 2
    delete_layer_rw({})
    delete_dataset_rw("")


@mock.patch("ckanext.wri.logic.action.update.delete_layer_rw")
@mock.patch("ckanext.wri.logic.action.update.create_layer_rw")
@mock.patch("ckan.plugins.toolkit.mail_user")
@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_a_committed_approval_keeps_resource_watch_objects_when_the_response_fails(
    mail_user, create_layer_rw, delete_layer_rw
):
    sysadmin = factories.Sysadmin()
    organization = factories.Organization()
    dataset = _layer_pending_dataset(organization["id"])
    context = _approval_context(sysadmin["name"])
    _store_layer_pending_dataset(dataset)
    create_layer_rw.return_value = {
        "url": "https://api.resourcewatch.org/v1/layer/created",
        "rw_id": "created-layer",
    }
    with mock.patch(
        "ckan.plugins.toolkit.get_action",
        side_effect=_failing_package_update(dataset["id"], True),
    ):
        with pytest.raises(ValidationError):
            get_action("approve_pending_dataset")(
                context, {"dataset_id": dataset["id"]}
            )
    create_layer_rw.assert_called_once()
    delete_layer_rw.assert_not_called()


@mock.patch("ckanext.wri.logic.action.update.delete_layer_rw")
@mock.patch("ckanext.wri.logic.action.update.create_layer_rw")
@mock.patch("ckan.plugins.toolkit.mail_user")
@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_an_uncommitted_approval_deletes_resource_watch_objects(
    mail_user, create_layer_rw, delete_layer_rw
):
    sysadmin = factories.Sysadmin()
    organization = factories.Organization()
    dataset = _layer_pending_dataset(organization["id"])
    context = _approval_context(sysadmin["name"])
    _store_layer_pending_dataset(dataset)
    created = {
        "url": "https://api.resourcewatch.org/v1/layer/created",
        "rw_id": "created-layer",
    }
    create_layer_rw.return_value = created
    with mock.patch(
        "ckan.plugins.toolkit.get_action",
        side_effect=_failing_package_update(dataset["id"], False),
    ):
        with pytest.raises(ValidationError):
            get_action("approve_pending_dataset")(
                context, {"dataset_id": dataset["id"]}
            )
    delete_layer_rw.assert_called_once_with(created)


@mock.patch("ckanext.wri.logic.action.update.delete_layer_rw")
@mock.patch(
    "ckanext.wri.logic.action.update._approval_revision_from_db",
    side_effect=RuntimeError("could not read the approval revision"),
)
@mock.patch("ckanext.wri.logic.action.update.create_layer_rw")
@mock.patch("ckan.plugins.toolkit.mail_user")
@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_an_unknown_approval_outcome_keeps_resource_watch_objects(
    mail_user, create_layer_rw, revision_from_db, delete_layer_rw
):
    sysadmin = factories.Sysadmin()
    organization = factories.Organization()
    dataset = _layer_pending_dataset(organization["id"])
    context = _approval_context(sysadmin["name"])
    _store_layer_pending_dataset(dataset)
    create_layer_rw.return_value = {
        "url": "https://api.resourcewatch.org/v1/layer/created",
        "rw_id": "created-layer",
    }
    with mock.patch(
        "ckan.plugins.toolkit.get_action",
        side_effect=_failing_package_update(dataset["id"], False),
    ):
        with pytest.raises(ValidationError):
            get_action("approve_pending_dataset")(
                context, {"dataset_id": dataset["id"]}
            )
    create_layer_rw.assert_called_once()
    delete_layer_rw.assert_not_called()


@mock.patch("ckan.plugins.toolkit.mail_user")
@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_reserve_pending_approval_rejects_a_revision_that_already_changed(mail_user):
    sysadmin = factories.Sysadmin()
    organization = factories.Organization()
    dataset = _approved_dataset(organization["id"])
    context = _approval_context(sysadmin["name"])
    get_action("pending_dataset_create")(
        context, {"package_id": dataset["id"], "package_data": dataset}
    )
    shown = get_action("pending_dataset_show")(
        context, {"package_id": dataset["id"]}
    )
    edited = dict(dataset)
    edited["title"] = "Saved before approval"
    get_action("pending_dataset_update")(
        context, {"package_id": dataset["id"], "package_data": edited}
    )
    with pytest.raises(ValidationError) as excinfo:
        get_action("reserve_pending_approval")(
            context,
            {
                "dataset_id": dataset["id"],
                "pending_last_modified": shown["last_modified"],
                "pending_row_present": True,
            },
        )
    assert "approve it again" in str(excinfo.value)
    stored = get_action("pending_dataset_show")(
        context, {"package_id": dataset["id"]}
    )
    assert stored["package_data"]["title"] == "Saved before approval"


def _expire_approval_reservation(package_id):
    package = model.Package.get(package_id)
    plugin_data = dict(package.plugin_data or {})
    reservation = dict(plugin_data["approval_reservation"])
    reservation["expires_at"] = "2000-01-01T00:00:00"
    plugin_data["approval_reservation"] = reservation
    package.plugin_data = plugin_data
    model.repo.commit()


@mock.patch("ckan.plugins.toolkit.mail_user")
@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_an_expired_approval_cannot_consume_a_row_another_approval_reserved(mail_user):
    sysadmin = factories.Sysadmin()
    organization = factories.Organization()
    dataset = _approved_dataset(organization["id"])
    context = _approval_context(sysadmin["name"])
    get_action("pending_dataset_create")(
        context, {"package_id": dataset["id"], "package_data": dataset}
    )
    shown = get_action("pending_dataset_show")(
        context, {"package_id": dataset["id"]}
    )
    first = get_action("reserve_pending_approval")(
        context,
        {
            "dataset_id": dataset["id"],
            "pending_last_modified": shown["last_modified"],
            "pending_row_present": True,
        },
    )
    _expire_approval_reservation(dataset["id"])
    second = get_action("reserve_pending_approval")(
        context,
        {
            "dataset_id": dataset["id"],
            "pending_last_modified": shown["last_modified"],
            "pending_row_present": True,
        },
    )
    assert second["token"] != first["token"]

    stale = dict(dataset)
    stale["advance_approval_revision"] = True
    stale["pending_row_present"] = True
    stale["pending_last_modified"] = shown["last_modified"]
    stale["approval_reservation_token"] = first["token"]
    stale["approval_status"] = "approved"
    stale["title"] = "Applied by the expired approval"
    with pytest.raises(ValidationError) as excinfo:
        get_action("old_package_update")(context, stale)
    assert "no longer holds" in str(excinfo.value)

    live = get_action("package_show")(context, {"id": dataset["id"]})
    assert live["title"] == "My dataset"
    stored = get_action("pending_dataset_show")(
        context, {"package_id": dataset["id"]}
    )
    assert stored["package_data"]["title"] == "My dataset"
    edited = dict(dataset)
    edited["title"] = "Saved while the second approval holds the row"
    with pytest.raises(ValidationError) as still_held:
        get_action("pending_dataset_update")(
            context, {"package_id": dataset["id"], "package_data": edited}
        )
    assert "being approved" in str(still_held.value)


@mock.patch("ckan.plugins.toolkit.mail_user")
@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_an_expired_reservation_is_renewed_when_this_approval_still_owns_it(mail_user):
    sysadmin = factories.Sysadmin()
    organization = factories.Organization()
    dataset = _approved_dataset(organization["id"])
    context = _approval_context(sysadmin["name"])
    get_action("pending_dataset_create")(
        context, {"package_id": dataset["id"], "package_data": dataset}
    )
    shown = get_action("pending_dataset_show")(
        context, {"package_id": dataset["id"]}
    )
    reserved = get_action("reserve_pending_approval")(
        context,
        {
            "dataset_id": dataset["id"],
            "pending_last_modified": shown["last_modified"],
            "pending_row_present": True,
        },
    )
    _expire_approval_reservation(dataset["id"])

    approved = dict(dataset)
    approved["advance_approval_revision"] = True
    approved["pending_row_present"] = True
    approved["pending_last_modified"] = shown["last_modified"]
    approved["approval_reservation_token"] = reserved["token"]
    approved["approval_status"] = "approved"
    approved["title"] = "Approved after the lease expired"
    get_action("old_package_update")(context, approved)

    live = get_action("package_show")(context, {"id": dataset["id"]})
    assert live["title"] == "Approved after the lease expired"
    assert PendingDatasets.get(dataset["id"]) is None
    assert _approval_revision(dataset["id"]) == 1


@mock.patch("ckan.plugins.toolkit.mail_user")
@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_approval_does_not_apply_or_delete_a_pending_edit_saved_after_the_read(mail_user):
    sysadmin = factories.Sysadmin()
    organization = factories.Organization()
    dataset = _approved_dataset(organization["id"])
    context = _approval_context(sysadmin["name"])
    get_action("pending_dataset_create")(
        context, {"package_id": dataset["id"], "package_data": dataset}
    )
    shown = get_action("pending_dataset_show")(
        context, {"package_id": dataset["id"]}
    )
    edited = dict(dataset)
    edited["title"] = "Saved during approval"
    get_action("pending_dataset_update")(
        context, {"package_id": dataset["id"], "package_data": edited}
    )

    stale = dict(dataset)
    stale["advance_approval_revision"] = True
    stale["pending_row_present"] = True
    stale["pending_last_modified"] = shown["last_modified"]
    stale["approval_status"] = "approved"
    with pytest.raises(ValidationError) as excinfo:
        get_action("old_package_update")(context, stale)

    assert "approve it again" in str(excinfo.value)
    live = get_action("package_show")(context, {"id": dataset["id"]})
    assert live["title"] == "My dataset"
    assert live["approval_status"] == "approved"
    assert _approval_revision(dataset["id"]) == 0
    stored = get_action("pending_dataset_show")(
        context, {"package_id": dataset["id"]}
    )
    assert stored["package_data"]["title"] == "Saved during approval"


@mock.patch("ckan.plugins.toolkit.mail_user")
@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_approval_deletes_only_the_pending_row_it_read(mail_user):
    sysadmin = factories.Sysadmin()
    organization = factories.Organization()
    dataset = _approved_dataset(organization["id"])
    context = _approval_context(sysadmin["name"])
    get_action("pending_dataset_create")(
        context, {"package_id": dataset["id"], "package_data": dataset}
    )
    shown = get_action("pending_dataset_show")(
        context, {"package_id": dataset["id"]}
    )

    approved = dict(dataset)
    approved["advance_approval_revision"] = True
    approved["pending_row_present"] = True
    approved["pending_last_modified"] = shown["last_modified"]
    approved["approval_status"] = "approved"
    get_action("old_package_update")(context, approved)

    assert PendingDatasets.get(dataset["id"]) is None
    assert _approval_revision(dataset["id"]) == 1
    # The trailing delete uses the same timestamp. The row is already gone,
    # and a newer save must not be required for this call to succeed.
    deleted = get_action("pending_dataset_delete")(
        context,
        {
            "package_id": dataset["id"],
            "last_modified": shown["last_modified"],
            "pending_row_present": True,
        },
    )
    assert deleted["deleted"] is False


@mock.patch("ckan.plugins.toolkit.mail_user")
@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_pending_dataset_delete_keeps_a_row_newer_than_the_approval_read(mail_user):
    sysadmin = factories.Sysadmin()
    organization = factories.Organization()
    dataset = _approved_dataset(organization["id"])
    context = _approval_context(sysadmin["name"])
    get_action("pending_dataset_create")(
        context, {"package_id": dataset["id"], "package_data": dataset}
    )
    shown = get_action("pending_dataset_show")(
        context, {"package_id": dataset["id"]}
    )
    edited = dict(dataset)
    edited["title"] = "Saved during approval"
    get_action("pending_dataset_update")(
        context, {"package_id": dataset["id"], "package_data": edited}
    )

    deleted = get_action("pending_dataset_delete")(
        context,
        {
            "package_id": dataset["id"],
            "last_modified": shown["last_modified"],
            "pending_row_present": True,
        },
    )
    assert deleted["deleted"] is False
    stored = get_action("pending_dataset_show")(
        context, {"package_id": dataset["id"]}
    )
    assert stored["package_data"]["title"] == "Saved during approval"

    deleted = get_action("pending_dataset_delete")(
        context,
        {
            "package_id": dataset["id"],
            "last_modified": stored["last_modified"],
            "pending_row_present": True,
        },
    )
    assert deleted["deleted"] is True
    assert PendingDatasets.get(dataset["id"]) is None


@mock.patch("ckan.plugins.toolkit.mail_user")
@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_approve_pending_dataset_leaves_a_save_that_lands_after_the_read(mail_user):
    sysadmin = factories.Sysadmin()
    organization = factories.Organization()
    dataset = _approved_dataset(organization["id"])
    context = _approval_context(sysadmin["name"])
    get_action("pending_dataset_create")(
        context, {"package_id": dataset["id"], "package_data": dataset}
    )
    original_get = PendingDatasets.get

    def get_then_save(package_id):
        current = original_get(package_id)
        if (
            current
            and package_id == dataset["id"]
            and not get_then_save.saved
        ):
            get_then_save.saved = True
            updated = dict(current["package_data"])
            updated["title"] = "Saved during approval"
            PendingDatasets.update(package_id, updated)
        return current

    get_then_save.saved = False
    with mock.patch.object(PendingDatasets, "get", side_effect=get_then_save):
        with pytest.raises(ValidationError) as excinfo:
            get_action("approve_pending_dataset")(
                context, {"dataset_id": dataset["id"]}
            )

    assert "approve it again" in str(excinfo.value)
    live = get_action("package_show")(context, {"id": dataset["id"]})
    assert live["title"] == "My dataset"
    stored = get_action("pending_dataset_show")(
        context, {"package_id": dataset["id"]}
    )
    assert stored["package_data"]["title"] == "Saved during approval"


def _approval_revision(package_id):
    package = model.Package.get(package_id)
    plugin_data = package.plugin_data or {}
    return plugin_data.get("approval_revision", 0)


def _approved_dataset(organization_id):
    dataset = factories.Dataset(
        private=False,
        rw_dataset=True,
        title="My dataset",
        wri_data=False,
        owner_org=organization_id,
        visibility_type="public",
        technical_notes="http://example.com/technical_notes.pdf",
        connectorType="rest",
        provider="cartodb",
        connectorUrl="https://example.com/api/data",
        authors=[{"name": "Datopian", "email": "datopian@example.com"}],
        maintainers=[{"name": "Datopian", "email": "datopian@example.com"}],
    )
    dataset["approval_status"] = "approved"
    dataset["visibility_type"] = "public"
    _set_package_extra(dataset["id"], "approval_status", "approved")
    _set_package_extra(dataset["id"], "visibility_type", "public")
    return dataset


@mock.patch("ckan.plugins.toolkit.mail_user")
@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_approving_a_dataset_advances_its_approval_revision(mail_user):
    sysadmin = factories.Sysadmin()
    organization = factories.Organization()
    dataset = _approved_dataset(organization["id"])
    context = {
        "model": model,
        "session": model.Session,
        "user": sysadmin["name"],
        "ignore_auth": True,
    }

    # The live dataset is already approved. Saving it is not an approval.
    get_action("old_package_update")(context, dict(dataset))
    assert _approval_revision(dataset["id"]) == 0

    approved = dict(dataset)
    approved["advance_approval_revision"] = True
    get_action("old_package_update")(context, approved)

    assert _approval_revision(dataset["id"]) == 1
    shown = get_action("package_show")({"ignore_auth": True}, {"id": dataset["id"]})
    assert "advance_approval_revision" not in shown
    assert all(
        extra.get("key") != "advance_approval_revision"
        for extra in shown.get("extras") or []
    )

    get_action("old_package_update")(
        {**context, "advance_approval_revision": True},
        dict(dataset),
    )
    assert _approval_revision(dataset["id"]) == 2


@mock.patch("ckan.plugins.toolkit.mail_user")
@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_resource_update_does_not_advance_approval_revision(mail_user):
    sysadmin = factories.Sysadmin()
    organization = factories.Organization()
    dataset = _approved_dataset(organization["id"])
    resource = factories.Resource(
        package_id=dataset["id"],
        name="Forest cover",
        url="https://example.com/data.csv",
        format="CSV",
    )
    assert _approval_revision(dataset["id"]) == 0

    payload = dict(resource)
    payload["name"] = "Forest cover revised"
    get_action("resource_update")(
        {
            "model": model,
            "session": model.Session,
            "user": sysadmin["name"],
            "ignore_auth": True,
        },
        payload,
    )

    assert _approval_revision(dataset["id"]) == 0
    shown = get_action("resource_show")({"ignore_auth": True}, {"id": resource["id"]})
    assert shown["name"] == "Forest cover revised"


@mock.patch("ckan.plugins.toolkit.mail_user")
@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_package_patch_stays_pending_when_a_resource_edit_lands_during_the_save(mail_user):
    editor = factories.User()
    sysadmin = factories.Sysadmin()
    organization = factories.Organization(
        users=[{"name": editor["name"], "capacity": "editor"}]
    )
    dataset = _approved_dataset(organization["id"])
    resource = factories.Resource(
        package_id=dataset["id"],
        name="Forest cover",
        url="https://example.com/data.csv",
        format="CSV",
    )
    get_action("pending_dataset_create")(
        {
            "model": model,
            "session": model.Session,
            "user": editor["name"],
            "ignore_auth": True,
        },
        {"package_id": dataset["id"], "package_data": dataset},
    )
    original_update = PendingDatasets.update

    def update_and_edit_resource(package_id, package_data):
        result = original_update(package_id, package_data)
        # resource_update forwards the live approved dataset. That write must
        # not advance the revision this save is about to compare.
        payload = dict(resource)
        payload["name"] = "Edited during save"
        get_action("resource_update")(
            {
                "model": model,
                "session": model.Session,
                "user": sysadmin["name"],
                "ignore_auth": True,
            },
            payload,
        )
        return result

    with mock.patch.object(PendingDatasets, "update", update_and_edit_resource):
        get_action("package_patch")(
            {
                "model": model,
                "session": model.Session,
                "user": editor["name"],
            },
            {
                "id": dataset["id"],
                "owner_org": organization["id"],
                "title": "Patched during resource edit",
                "technical_notes": dataset["technical_notes"],
                "maintainers": dataset["maintainers"],
            },
        )

    live = get_action("package_show")({"ignore_auth": True}, {"id": dataset["id"]})
    assert live["approval_status"] == "pending"
    assert live["visibility_type"] == "public"
    stored = get_action("pending_dataset_show")(
        {"ignore_auth": True}, {"package_id": dataset["id"]}
    )
    assert stored["package_data"]["title"] == "Patched during resource edit"


@mock.patch("ckan.plugins.toolkit.mail_user")
@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_pending_dataset_update_rejects_a_payload_for_a_different_dataset(mail_user):
    sysadmin = factories.Sysadmin()
    organization = factories.Organization()
    dataset_fields = dict(
        private=False,
        rw_dataset=True,
        title="My dataset",
        wri_data=False,
        technical_notes="http://example.com/technical_notes.pdf",
        connectorType="rest",
        provider="cartodb",
        connectorUrl="https://example.com/api/data",
        authors=[{"name": "Datopian", "email": "datopian@example.com"}],
        maintainers=[{"name": "Datopian", "email": "datopian@example.com"}],
    )
    dataset = factories.Dataset(owner_org=organization["id"], **dataset_fields)
    other = factories.Dataset(
        owner_org=organization["id"], name="mismatched-dataset", **dataset_fields
    )
    context = {
        "model": model,
        "session": model.Session,
        "user": sysadmin["name"],
    }
    get_action("pending_dataset_create")(
        context,
        {"package_id": dataset["id"], "package_data": dataset},
    )

    with pytest.raises(ValidationError):
        get_action("pending_dataset_update")(
            context,
            {
                "package_id": dataset["name"],
                "package_data": {**dataset, "id": other["id"], "title": "Stolen"},
            },
        )

    stored = get_action("pending_dataset_show")(
        context, {"package_id": dataset["id"]}
    )
    assert stored["package_data"]["id"] == dataset["id"]
    assert stored["package_data"]["title"] != "Stolen"

    same_dataset = get_action("pending_dataset_update")(
        context,
        {
            "package_id": dataset["id"],
            "package_data": {**dataset, "id": dataset["name"], "title": "Same dataset"},
        },
    )
    assert same_dataset["package_data"]["id"] == dataset["id"]
    assert same_dataset["package_data"]["title"] == "Same dataset"


@mock.patch("ckan.plugins.toolkit.mail_user")
@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_approve_pending_dataset_rejects_a_payload_for_a_different_dataset(mail_user):
    sysadmin = factories.Sysadmin()
    organization = factories.Organization()
    dataset_fields = dict(
        private=False,
        rw_dataset=True,
        title="My dataset",
        wri_data=False,
        technical_notes="http://example.com/technical_notes.pdf",
        connectorType="rest",
        provider="cartodb",
        connectorUrl="https://example.com/api/data",
        authors=[{"name": "Datopian", "email": "datopian@example.com"}],
        maintainers=[{"name": "Datopian", "email": "datopian@example.com"}],
    )
    dataset = factories.Dataset(owner_org=organization["id"], **dataset_fields)
    other = factories.Dataset(
        owner_org=organization["id"],
        name="approval-other-dataset",
        title="Other dataset",
        **{key: value for key, value in dataset_fields.items() if key != "title"},
    )
    context = {
        "model": model,
        "session": model.Session,
        "user": sysadmin["name"],
    }
    get_action("pending_dataset_create")(
        context,
        {"package_id": dataset["id"], "package_data": dataset},
    )
    PendingDatasets.update(
        dataset["id"],
        {**dataset, "id": other["id"], "title": "Stolen"},
    )

    with pytest.raises(ValidationError):
        get_action("approve_pending_dataset")(
            context, {"dataset_id": dataset["id"]}
        )

    unchanged = get_action("package_show")(context, {"id": other["id"]})
    assert unchanged["title"] == "Other dataset"


@mock.patch("ckan.plugins.toolkit.mail_user")
@pytest.mark.ckan_config("ckan.auth.allow_dataset_collaborators", True)
@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_pending_dataset_update_follows_package_update_for_a_public_collaborator(mail_user):
    sysadmin = factories.Sysadmin()
    collaborator = factories.User()
    organization = factories.Organization()
    dataset = factories.Dataset(
        private=False,
        rw_dataset=True,
        title="Public dataset",
        wri_data=False,
        owner_org=organization["id"],
        visibility_type="public",
        technical_notes="http://example.com/technical_notes.pdf",
        connectorType="rest",
        provider="cartodb",
        connectorUrl="https://example.com/api/data",
        authors=[{"name": "Datopian", "email": "datopian@example.com"}],
        maintainers=[{"name": "Datopian", "email": "datopian@example.com"}],
    )
    sysadmin_context = {
        "model": model,
        "session": model.Session,
        "user": sysadmin["name"],
        "ignore_auth": True,
    }
    get_action("package_collaborator_create")(
        sysadmin_context,
        {
            "id": dataset["id"],
            "user_id": collaborator["id"],
            "capacity": "editor",
        },
    )
    get_action("pending_dataset_create")(
        sysadmin_context,
        {"package_id": dataset["id"], "package_data": dataset},
    )

    updated = dict(dataset)
    updated["title"] = "Collaborator title"
    with pytest.raises(NotAuthorized):
        get_action("pending_dataset_update")(
            {
                "model": model,
                "session": model.Session,
                "user": collaborator["name"],
            },
            {"package_id": dataset["id"], "package_data": updated},
        )

    stored = get_action("pending_dataset_show")(
        sysadmin_context, {"package_id": dataset["id"]}
    )
    assert stored["package_data"]["title"] == "Public dataset"


@mock.patch("ckan.plugins.toolkit.mail_user")
@pytest.mark.ckan_config("ckan.auth.allow_dataset_collaborators", True)
@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_pending_dataset_update_checks_groups_for_a_creator_and_collaborator(mail_user):
    sysadmin = factories.Sysadmin()
    creator = factories.User()
    collaborator = factories.User()
    organization = factories.Organization()
    allowed_topic = factories.Group(
        users=[{"name": creator["name"], "capacity": "member"}]
    )
    foreign_group = factories.Group()
    dataset = factories.Dataset(
        private=True,
        rw_dataset=True,
        title="Private dataset",
        wri_data=False,
        owner_org=organization["id"],
        visibility_type="private",
        technical_notes="http://example.com/technical_notes.pdf",
        connectorType="rest",
        provider="cartodb",
        connectorUrl="https://example.com/api/data",
        authors=[{"name": "Datopian", "email": "datopian@example.com"}],
        maintainers=[{"name": "Datopian", "email": "datopian@example.com"}],
    )
    created = model.Package.get(dataset["id"])
    created.creator_user_id = creator["id"]
    model.repo.commit()
    _set_package_extra(dataset["id"], "visibility_type", "private")

    sysadmin_context = {
        "model": model,
        "session": model.Session,
        "user": sysadmin["name"],
        "ignore_auth": True,
    }
    get_action("package_collaborator_create")(
        sysadmin_context,
        {
            "id": dataset["id"],
            "user_id": collaborator["id"],
            "capacity": "editor",
        },
    )
    get_action("pending_dataset_create")(
        sysadmin_context,
        {"package_id": dataset["id"], "package_data": dataset},
    )

    creator_context = {
        "model": model,
        "session": model.Session,
        "user": creator["name"],
    }
    updated = dict(dataset)
    updated["title"] = "Creator title"
    updated["groups"] = [{"id": allowed_topic["id"], "name": allowed_topic["name"]}]
    result = get_action("pending_dataset_update")(
        creator_context,
        {"package_id": dataset["id"], "package_data": updated},
    )
    assert result["package_data"]["title"] == "Creator title"

    # Neither role has update_dataset on the organization, so package_update
    # returns from its creator or collaborator fallback without a group check.
    updated["groups"] = [{"id": foreign_group["id"], "name": foreign_group["name"]}]
    with pytest.raises(NotAuthorized):
        get_action("pending_dataset_update")(
            creator_context,
            {"package_id": dataset["id"], "package_data": updated},
        )

    collaborator_context = {
        "model": model,
        "session": model.Session,
        "user": collaborator["name"],
    }
    updated["title"] = "Collaborator title"
    updated["groups"] = []
    result = get_action("pending_dataset_update")(
        collaborator_context,
        {"package_id": dataset["id"], "package_data": updated},
    )
    assert result["package_data"]["title"] == "Collaborator title"

    updated["applications"] = [{"id": foreign_group["id"], "name": foreign_group["name"]}]
    with pytest.raises(NotAuthorized):
        get_action("pending_dataset_update")(
            collaborator_context,
            {"package_id": dataset["id"], "package_data": updated},
        )

    stored = get_action("pending_dataset_show")(
        {"ignore_auth": True}, {"package_id": dataset["id"]}
    )
    assert stored["package_data"]["title"] == "Collaborator title"
    stored_group_ids = [group.get("id") for group in stored["package_data"].get("groups") or []]
    assert foreign_group["id"] not in stored_group_ids


@mock.patch("ckan.plugins.toolkit.mail_user")
@pytest.mark.usefixtures(
    "with_plugins", "test_request_context"
)
def test_pending_dataset_delete(mail_user):
    user = factories.Sysadmin()
    organization = factories.Organization()
    dataset = factories.Dataset(
        notes="My dataset description",
        private=False,
        rw_dataset=True,
        title="My dataset",
        wri_data=False,
        owner_org=organization['id'],
        technical_notes="http://example.com/technical_notes.pdf",
        connectorType="rest",
        provider="cartodb",
        connectorUrl="https://example.com/api/data",
        authors=[{"name": "Datopian", "email": "datopian@example.com"}],
        maintainers=[{"name": "Datopian", "email": "datopian@example.com"}]
    )

    data_dict = {
        "package_id": dataset["id"],
        "package_data": dataset,
    }
    context = {
        "user": user["name"],
        "user_obj": user,
    }
    context["auth_user_obj"] = model.User.get(context["user"])

    get_action("pending_dataset_create")(context, data_dict)
    data_dict["creator_id"] = model.User.get(context["user"]).id

    result = get_action("pending_dataset_show")(context, {"package_id": dataset["id"]})

    assert result["package_id"] == dataset["id"]
    assert result["package_data"] == dataset

    get_action("pending_dataset_delete")(context, {"package_id": dataset["id"]})

    try:
        get_action("pending_dataset_show")(context, {"package_id": dataset["id"]})
    except Exception as e:
        assert e.message == f"Pending Dataset not found: {dataset['id']}"


@mock.patch("ckan.plugins.toolkit.mail_user")
@pytest.mark.usefixtures(
    "with_plugins", "test_request_context"
)
def test_pending_diff_show(mail_user):
    userobj_sysadmin = factories.Sysadmin()
    session = model.Session
    context_sysadmin = {
        "model": model,
        "session": session,
        "user": userobj_sysadmin["name"],
        "user_obj": userobj_sysadmin,
    }
    organization = factories.Organization()
    dataset_public = {
        "type": "dataset",
        "title": "Test Dataset Schema",
        "name": "public-dataset",
        "url": "http://example.com/dataset.json",
        "language": "en",
        "project": "American Cities Climate Challenge: Renewables Accelerator (U.S. Energy)",
        "technical_notes": "http://example.com/technical_notes.pdf",
        "tag_string": "Economy,Health,Governance",
        "temporal_coverage_start": "2007",
        "temporal_coverage_end": "2011",
        "update_frequency": "annually",
        "citation": "Citation information",
        "visibility_type": "public",
        "license_id": "cc-by-4.0",
        "featured_dataset": True,
        "short_description": "A short description of the dataset",
        "private": False,
        "notes": "Some useful notes about the data",
        "author": "Joe Bloggs",
        "author_email": "joe@example.com",
        "maintainer": "Joe Bloggs",
        "maintainer_email": "joe@example.com",
        "function": "This data is used to...",
        "restrictions": "This data is restricted to...",
        "reason_for_adding": "This data is being added because...",
        "learn_more": "https://example.com/learn_more.pdf",
        "cautions": "This data should be used with caution because...",
        "methodology": "A short methodology of the dataset",
        "owner_org": organization['id'],
        "authors": [{"name": "Datopian", "email": "datopian@example.com"}],
        "maintainers": [{"name": "Datopian", "email": "datopian@example.com"}]
    }
    try:
        get_action("dataset_purge")(
            context={"ignore_auth": True}, data_dict={"id": dataset_public["name"]}
        )
    except Exception:
        pass

    result_create_public = get_action("package_create")(
        context=context_sysadmin, data_dict=dataset_public
    )
    result_sysadmin_get_public = get_action("package_show")(
        context=context_sysadmin, data_dict={"id": result_create_public["name"]}
    )
    data_dict = {
        "package_id": result_sysadmin_get_public["id"],
        "package_data": result_sysadmin_get_public,
    }

    updated_dataset = result_sysadmin_get_public.copy()
    updated_dataset["title"] = "New Title"
    updated_dataset["notes"] = "New description"
    updated_dataset["rw_dataset"] = False
    updated_dataset["wri_data"] = True

    data_dict = {
        "package_id": result_sysadmin_get_public["id"],
        "package_data": updated_dataset,
    }

    get_action("pending_dataset_update")(context_sysadmin, data_dict)

    _result = get_action("pending_diff_show")(context_sysadmin, {"package_id": result_sysadmin_get_public["id"]})
    result = _result["diff"]

    assert result["title"]["new_value"] == "New Title"
    assert result["notes"]["new_value"] == "New description"
    assert result["wri_data"]["new_value"] is True

    get_action("dataset_purge")(
        context={"ignore_auth": True}, data_dict={"id": result_sysadmin_get_public["name"]}
    )
