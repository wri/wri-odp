import pytest

from ckan.logic import NotFound, get_action, ValidationError
from ckanext.wri.logic.validators import dataset_cross_fields
from ckan import model
import ckan.tests.factories as factories
from ckan.logic import get_action
import unittest.mock as mock


@mock.patch("ckan.plugins.toolkit.mail_user")
@pytest.mark.usefixtures(u"with_plugins", u"test_request_context")
def test_package_create(mail_user):
    userobj = factories.Sysadmin()
    session = model.Session
    context = {
        "model": model, "session": session,
        "user": userobj["name"], "ignore_auth": True,
        "user_obj": userobj
    }
    context["auth_user_obj"] = model.User.get(context["user"])

    organization_dict = factories.Organization()
    group_dict = factories.Group()
    application_group_name = "test-application-group-schema"

    try:
        get_action("group_purge")(
            context={"ignore_auth": True},
            data_dict={"id": application_group_name}
        )
    except NotFound:
        pass

    application_group_dict = get_action("group_create")(
        context=context,
        data_dict={
            "name": application_group_name,
            "title": "Test Application Group Schema",
            "description": "A description of the application group",
            "homepage_url": "http://example.com",
            "type": "application"
        }
    )

    dataset = {
        "type": "dataset",
        "title": "Test Dataset Schema",
        "name": "test-dataset-schema",
        "url": "http://example.com/dataset.json",
        "language": "en",
        "owner_org": organization_dict["id"],
        "project": "American Cities Climate Challenge: Renewables Accelerator (U.S. Energy)",
        "groups": [
            {"id": application_group_dict["id"]},
            {"id": group_dict["id"]}
        ],
        "technical_notes": "http://example.com/technical_notes.pdf",
        "tag_string": "Economy,Health,Governance",
        "temporal_coverage_start": "2007",
        "temporal_coverage_end": "2011",
        "update_frequency": "annually",
        "citation": "Citation information",
        "visibility_type": "public",
        "license_id": "cc-by-4.0",
        "license_type_id": "cc-by-nc-sa-4-0",
        "draft": False,
        "featured_dataset": True,
        "short_description": "A short description of the dataset",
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
        "authors": [{"name": "Datopian", "email": "datopian@example.com"}],
        "maintainers": [{"name": "Datopian", "email": "datopian@example.com"}]
    }

    try:
        get_action("dataset_purge")(
            context={"ignore_auth": True},
            data_dict={"id": dataset["name"]}
        )
    except NotFound:
        pass

    result = get_action("package_create")(
        context=context,
        data_dict=dataset
    )

    tag_string = dataset["tag_string"].split(",")

    context.pop("for_create", None)
    context.pop("for_approval", None)

    result = get_action("package_show")(
        context=context,
        data_dict={"id": dataset["name"]}
    )

    assert result["title"] == dataset["title"]
    assert result["name"] == dataset["name"]
    assert result["url"] == dataset["url"]
    assert result["language"] == dataset["language"]
    assert result["owner_org"] == organization_dict["id"]
    assert result["project"] == dataset["project"]
    assert result["groups"][0]["name"] == group_dict["name"]
    assert result["technical_notes"] == dataset["technical_notes"]
    assert all(
        tag["name"] in tag_string for tag in result["tags"]
    )
    assert result["temporal_coverage_start"] == dataset["temporal_coverage_start"]
    assert result["temporal_coverage_end"] == dataset["temporal_coverage_end"]
    assert result["update_frequency"] == dataset["update_frequency"]
    assert result["citation"] == dataset["citation"]
    assert result["visibility_type"] == dataset["visibility_type"]
    assert result["license_id"] == dataset["license_id"]
    assert result["license_type_id"] == dataset["license_type_id"]
    assert result["draft"] is False
    assert result["featured_dataset"] is True
    assert result["short_description"] == dataset["short_description"]
    assert result["notes"] == dataset["notes"]
    assert result["author"] == dataset["author"]
    assert result["author_email"] == dataset["author_email"]
    assert result["maintainer"] == dataset["maintainer"]
    assert result["maintainer_email"] == dataset["maintainer_email"]
    assert result["function"] == dataset["function"]
    assert result["restrictions"] == dataset["restrictions"]
    assert result["reason_for_adding"] == dataset["reason_for_adding"]
    assert result["learn_more"] == dataset["learn_more"]
    assert result["cautions"] == dataset["cautions"]
    assert result["methodology"] == dataset["methodology"]
    assert application_group_dict["id"] in [group["id"] for group in result["groups"]]
    assert application_group_dict["name"] in [group["name"] for group in result["groups"]]
    assert application_group_dict["title"] in [group["title"] for group in result["groups"]]
    assert application_group_dict["type"] in [group["type"] for group in result["groups"]]

    license_patch_data = {
        "id": result["id"],
        "owner_org": dataset["owner_org"],
        "technical_notes": dataset["technical_notes"],
        "maintainers": dataset["maintainers"],
        "resources": [],
    }
    updated_license = get_action("package_patch")(
        context=context,
        data_dict={**license_patch_data, "license_type_id": "cc-zero-1-0"}
    )
    assert updated_license["license_type_id"] == "cc-zero-1-0"
    assert updated_license["license_id"] == dataset["license_id"]

    updated_legacy_license = get_action("package_patch")(
        context=context,
        data_dict={**license_patch_data, "license_id": "other-open"}
    )
    assert updated_legacy_license["license_id"] == "other-open"
    assert updated_legacy_license["license_type_id"] == "cc-zero-1-0"

    invalid_urls = ["invalid_url_1", "invalid_url_2", "invalid_url_3"]

    for field_name in ["url", "technical_notes", "learn_more"]:
        for invalid_url in invalid_urls:
            updated_dataset = dataset.copy()
            updated_dataset[field_name] = invalid_url

            with pytest.raises(ValidationError) as excinfo:
                get_action("package_update")(
                    context=context,
                    data_dict=updated_dataset
                )

            assert "Please provide a valid URL" in str(excinfo.value)

    invalid_language = "not a language"
    updated_dataset = dataset.copy()
    updated_dataset["language"] = invalid_language

    with pytest.raises(ValidationError) as excinfo:
        get_action("package_update")(
            context=context,
            data_dict=updated_dataset
        )

    assert "Value must be a valid ISO 639-1 language code" in str(excinfo.value)

    try:
        get_action("dataset_purge")(
            context={"ignore_auth": True},
            data_dict={"id": dataset["name"]}
        )
    except NotFound:
        pass

    try:
        get_action("group_purge")(
            context={"ignore_auth": True},
            data_dict={"id": application_group_dict["name"]}
        )
    except NotFound:
        pass


def _rw_dataset_payload(organization_id, **overrides):
    payload = {
        "title": "Resource Watch dataset",
        "owner_org": organization_id,
        "rw_dataset": True,
        "visibility_type": "private",
        "maintainers": [{"name": "Datopian", "email": "datopian@example.com"}],
        "resources": [],
    }
    payload.update(overrides)
    return payload


@mock.patch("ckan.plugins.toolkit.mail_user")
@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_new_rw_dataset_with_an_id_requires_connector_fields(mail_user):
    user = factories.Sysadmin()
    organization = factories.Organization()
    context = {
        "model": model,
        "session": model.Session,
        "user": user["name"],
        "ignore_auth": True,
    }
    missing_id = "11111111-1111-1111-1111-111111111111"

    with pytest.raises(ValidationError) as missing:
        get_action("package_create")(
            context,
            _rw_dataset_payload(organization["id"], id=missing_id),
        )

    assert "connectorType" in missing.value.error_dict
    assert model.Package.get(missing_id) is None

    with pytest.raises(ValidationError) as no_id:
        get_action("package_create")(
            context,
            _rw_dataset_payload(organization["id"]),
        )

    assert "connectorType" in no_id.value.error_dict


@mock.patch("ckan.plugins.toolkit.mail_user")
@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_existing_rw_dataset_can_be_saved_without_connector_fields(mail_user):
    user = factories.Sysadmin()
    organization = factories.Organization()
    dataset = factories.Dataset(
        owner_org=organization["id"],
        rw_dataset=True,
        title="Existing RW dataset",
        visibility_type="private",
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

    shown = get_action("package_show")({"ignore_auth": True}, {"id": dataset["id"]})
    assert "connectorType" not in shown
    dataset_cross_fields(
        context,
        _rw_dataset_payload(
            organization["id"],
            id=dataset["id"],
            title="Existing RW dataset revised",
        ),
    )


@mock.patch("ckan.plugins.toolkit.mail_user")
@pytest.mark.usefixtures("with_plugins", "test_request_context")
def test_promoting_a_regular_dataset_to_rw_requires_connector_fields(mail_user):
    user = factories.Sysadmin()
    organization = factories.Organization()
    dataset = factories.Dataset(
        owner_org=organization["id"],
        rw_dataset=False,
        title="Regular dataset",
        visibility_type="private",
        technical_notes="http://example.com/technical_notes.pdf",
        authors=[{"name": "Datopian", "email": "datopian@example.com"}],
        maintainers=[{"name": "Datopian", "email": "datopian@example.com"}],
    )
    context = {
        "model": model,
        "session": model.Session,
        "user": user["name"],
        "ignore_auth": True,
    }

    with pytest.raises(ValidationError) as excinfo:
        dataset_cross_fields(
            context,
            _rw_dataset_payload(
                organization["id"],
                id=dataset["id"],
                title="Now an RW dataset",
            ),
        )

    assert "connectorType" in excinfo.value.error_dict
    shown = get_action("package_show")({"ignore_auth": True}, {"id": dataset["id"]})
    assert shown["rw_dataset"] is False
    assert shown["title"] == "Regular dataset"
