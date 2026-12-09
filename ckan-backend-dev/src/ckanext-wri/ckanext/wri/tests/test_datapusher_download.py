import json

import pytest
import unittest.mock as mock

import ckan.plugins.toolkit as toolkit
import ckan.tests.factories as factories
from ckan import model
from ckan.logic import NotAuthorized, ValidationError, get_action

from ckanext.wri.logic.action.datapusher_download import datastore_download_sql


def _dataset(organization_id, **kwargs):
    return factories.Dataset(
        owner_org=organization_id,
        technical_notes="http://example.com/technical_notes.pdf",
        authors=[{"name": "Datopian", "email": "datopian@example.com"}],
        maintainers=[{"name": "Datopian", "email": "datopian@example.com"}],
        **kwargs,
    )


def _anon_context():
    return {"model": model, "session": model.Session, "user": ""}


def test_datastore_download_sql_is_bound_to_the_resource_id():
    resource_id = "550e8400-e29b-41d4-a716-446655440000"
    assert datastore_download_sql(resource_id) == 'SELECT * FROM "{}"'.format(
        resource_id
    )


@pytest.mark.parametrize(
    "resource_id",
    [
        "",
        None,
        "550e8400-e29b-41d4-a716-446655440000; SELECT pg_sleep(5)",
        '550e8400-e29b-41d4-a716-446655440000"',
        "id with spaces",
        "../secrets",
        "id' OR 1=1",
    ],
)
def test_datastore_download_sql_rejects_untrusted_ids(resource_id):
    with pytest.raises(ValidationError):
        datastore_download_sql(resource_id)


@pytest.mark.usefixtures("with_plugins", "clean_db")
def test_prefect_download_from_store_hides_private_resources():
    organization = factories.Organization()
    dataset = _dataset(organization["id"], private=True)
    resource = factories.Resource(package_id=dataset["id"])

    with pytest.raises(NotAuthorized):
        get_action("prefect_download_from_store")(
            _anon_context(),
            {
                "resource_id": resource["id"],
                "format": "CSV",
                "provider": "datastore",
                "sql": "SELECT * FROM \"user\"",
            },
        )


@pytest.mark.usefixtures("with_plugins", "clean_db")
def test_prefect_download_from_store_ignores_caller_sql():
    factories.Sysadmin(name="ckan_admin")
    organization = factories.Organization()
    dataset = _dataset(organization["id"])
    resource = factories.Resource(package_id=dataset["id"])
    injected = "SELECT pg_read_file('/etc/passwd'); SELECT * FROM \"user\""

    toolkit.config["ckanext.wri.prefect_url"] = "http://prefect.test/"
    toolkit.config["ckanext.wri.datapusher_deployment_name"] = "test-deploy"

    with mock.patch(
        "ckanext.wri.logic.action.datapusher_download.uploader.BaseS3Uploader"
    ) as s3_cls, mock.patch(
        "ckanext.wri.logic.action.datapusher_download.requests.get"
    ) as get_mock, mock.patch(
        "ckanext.wri.logic.action.datapusher_download.requests.post"
    ) as post_mock:
        s3_cls.return_value.get_signed_url_to_key.side_effect = Exception("no cache")
        get_mock.return_value.ok = True
        get_mock.return_value.json.return_value = {"id": "deployment-id"}
        post_mock.return_value.ok = True
        post_mock.return_value.status_code = 200
        post_mock.return_value.json.return_value = {"id": "run-id"}

        result = get_action("prefect_download_from_store")(
            _anon_context(),
            {
                "resource_id": resource["id"],
                "format": "CSV",
                "provider": "datastore",
                "sql": injected,
                "email": "reader@example.com",
            },
        )

    assert result is True
    body = json.loads(post_mock.call_args.kwargs["data"])
    expected = 'SELECT * FROM "{}"'.format(resource["id"])
    assert body["parameters"]["sql"] == expected
    assert injected not in json.dumps(body)
    assert body["parameters"]["resource_id"] == resource["id"]
