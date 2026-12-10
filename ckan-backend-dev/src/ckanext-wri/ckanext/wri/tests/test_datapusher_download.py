import json
from urllib.parse import urlparse

import pytest
import unittest.mock as mock

import ckan.plugins.toolkit as toolkit
import ckan.tests.factories as factories
from ckan import model
from ckan.logic import NotAuthorized, ValidationError, get_action

from ckanext.wri.logic.action.datapusher_download import (
    datastore_download_sql,
    trusted_rw_download,
)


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


def test_datastore_download_sql_accepts_a_carto_table_name():
    assert datastore_download_sql("forest_cover") == 'SELECT * FROM "forest_cover"'


def test_trusted_rw_download_uses_stored_metadata():
    resource = {
        "id": "550e8400-e29b-41d4-a716-446655440000",
        "tableName": "forest_cover",
        "connectorUrl": "https://wri-rw.carto.com:443/api/v2/sql?q=",
    }
    table_name, carto_account = trusted_rw_download(resource, {})
    assert table_name == "forest_cover"
    assert carto_account == "wri-rw"


def test_trusted_rw_download_reads_package_extras():
    package = {
        "extras": [
            {"key": "tableName", "value": "forest_cover"},
            {
                "key": "connectorUrl",
                "value": "https://wri-rw.carto.com/api/v2/sql?q=",
            },
        ]
    }
    table_name, carto_account = trusted_rw_download(
        {"id": "550e8400-e29b-41d4-a716-446655440000"}, package
    )
    assert table_name == "forest_cover"
    assert carto_account == "wri-rw"


def test_trusted_rw_download_rejects_an_injected_table_name():
    resource = {
        "tableName": 'forest"; DROP TABLE foo',
        "connectorUrl": "https://wri-rw.carto.com/api/v2/sql?q=",
    }
    with pytest.raises(ValidationError):
        trusted_rw_download(resource, {})


def test_trusted_rw_download_ignores_a_non_carto_connector():
    resource = {
        "tableName": "forest_cover",
        "connectorUrl": "https://evil.example/wri-rw.carto.com",
        "rw_id": "not a safe id",
    }
    with pytest.raises(ValidationError):
        trusted_rw_download(resource, {})


def test_trusted_rw_download_fills_gaps_from_the_stored_rw_dataset():
    package = {"rw_id": "rw-dataset-1"}
    resource = {"connectorUrl": "https://evil.example/"}
    with mock.patch(
        "ckanext.wri.logic.action.datapusher_download.requests.get"
    ) as get_mock:
        get_mock.return_value.ok = True
        get_mock.return_value.json.return_value = {
            "data": {
                "attributes": {
                    "tableName": "forest_cover",
                    "connectorUrl": "https://wri-rw.carto.com/api/v2/sql?q=",
                }
            }
        }
        table_name, carto_account = trusted_rw_download(resource, package)

    assert table_name == "forest_cover"
    assert carto_account == "wri-rw"
    assert get_mock.call_args.args[0] == (
        "https://api.resourcewatch.org/v1/dataset/rw-dataset-1"
    )
    assert get_mock.call_args.kwargs["allow_redirects"] is False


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
    assert body["parameters"]["table_name"] == resource["id"]
    assert body["parameters"]["carto_account"] == ""
    assert injected not in json.dumps(body)
    assert body["parameters"]["resource_id"] == resource["id"]


def _rw_attributes():
    return {
        "data": {
            "attributes": {
                "tableName": "forest_cover",
                "connectorUrl": "https://wri-rw.carto.com:443/api/v2/sql?q=",
            }
        }
    }


@pytest.mark.usefixtures("with_plugins", "clean_db")
def test_prefect_download_from_store_uses_the_rw_table_name():
    factories.Sysadmin(name="ckan_admin")
    organization = factories.Organization()
    dataset = _dataset(organization["id"], rw_id="rw-dataset-1")
    resource = factories.Resource(package_id=dataset["id"])
    injected = "SELECT pg_read_file('/etc/passwd'); SELECT * FROM \"user\""

    toolkit.config["ckanext.wri.prefect_url"] = "http://prefect.test/"
    toolkit.config["ckanext.wri.datapusher_deployment_name"] = "test-deploy"

    def get_response(url, *args, **kwargs):
        response = mock.Mock()
        response.ok = True
        response.status_code = 200
        hostname = urlparse(str(url)).hostname or ""
        if hostname == "resourcewatch.org" or hostname.endswith(".resourcewatch.org"):
            response.json.return_value = _rw_attributes()
        else:
            response.json.return_value = {"id": "deployment-id"}
        return response

    with mock.patch(
        "ckanext.wri.logic.action.datapusher_download.uploader.BaseS3Uploader"
    ) as s3_cls, mock.patch(
        "ckanext.wri.logic.action.datapusher_download.requests.get",
        side_effect=get_response,
    ), mock.patch(
        "ckanext.wri.logic.action.datapusher_download.requests.post"
    ) as post_mock:
        s3_cls.return_value.get_signed_url_to_key.side_effect = Exception("no cache")
        post_mock.return_value.ok = True
        post_mock.return_value.status_code = 200
        post_mock.return_value.json.return_value = {"id": "run-id"}

        result = get_action("prefect_download_from_store")(
            _anon_context(),
            {
                "resource_id": resource["id"],
                "format": "CSV",
                "provider": "rw",
                "sql": injected,
                "carto_account": "evil.example",
                "rw_id": "attacker-dataset",
                "email": "reader@example.com",
            },
        )

    assert result is True
    body = json.loads(post_mock.call_args.kwargs["data"])
    assert body["parameters"]["sql"] == 'SELECT * FROM "forest_cover"'
    assert body["parameters"]["table_name"] == "forest_cover"
    assert body["parameters"]["carto_account"] == "wri-rw"
    assert body["parameters"]["rw_id"] == "rw-dataset-1"
    assert body["parameters"]["resource_id"] == resource["id"]
    payload = json.dumps(body)
    assert injected not in payload
    assert "evil.example" not in payload
    assert "attacker-dataset" not in payload
