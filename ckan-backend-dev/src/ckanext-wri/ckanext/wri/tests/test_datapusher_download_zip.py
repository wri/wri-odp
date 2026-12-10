import json

import pytest
import unittest.mock as mock

import ckan.plugins.toolkit as toolkit
import ckan.tests.factories as factories
from ckan import model
from ckan.logic import NotAuthorized, ValidationError, get_action

from ckanext.wri.logic.action.datapusher_download_zip import zip_targets_for_package


TILE = (
    "/vsis3/bucket/org/gfw/v1/raster/epsg-4326/10/100000/decile/geotiff/30N_000E.tif"
)
GFW_URL = (
    "https://data-api.globalforestwatch.org/dataset/gfw/v1/download/geotiff"
    "?grid=10/100000&tile_id=30N_000E&pixel_meaning=decile"
)
STORED_KEY = "org/ckan/resources/res-1/forest.csv"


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


def test_zip_targets_keep_only_files_stored_on_the_dataset():
    package = {
        "id": "dataset-1",
        "owner_org": "org",
        "resources": [
            {
                "id": "res-1",
                "url_type": "upload",
                "key": STORED_KEY,
                "url": "forest.csv",
            },
            {
                "id": "res-2",
                "url_type": "data-api-dataset",
                "data_api_dataset_id": "gfw",
                "data_api_version": "v1",
                "data_api_tiles": [TILE],
            },
        ],
    }

    assert zip_targets_for_package(package, ["res-1"], [STORED_KEY, "https://evil.example/secret"]) == [
        STORED_KEY
    ]
    assert zip_targets_for_package(package, ["res-2"], [GFW_URL, "http://169.254.169.254/"]) == [
        GFW_URL
    ]


def test_zip_targets_allow_filenames_the_uploader_generates():
    hyphenated = "org/ckan/resources/res-1/-logo-ab12cd34.csv"
    long_name = ("a" * 240) + "-ab12cd34." + ("z" * 16)
    long_key = "org/ckan/resources/res-2/" + long_name
    package = {
        "resources": [
            {"id": "res-1", "url_type": "upload", "key": hyphenated},
            {"id": "res-2", "url_type": "upload", "key": long_key},
        ]
    }
    assert zip_targets_for_package(package, ["res-1"], [hyphenated]) == [hyphenated]
    assert zip_targets_for_package(package, ["res-2"], [long_key]) == [long_key]


def test_zip_targets_reject_another_resources_object_key():
    package = {
        "owner_org": "org",
        "resources": [
            {
                "id": "res-1",
                "url_type": "upload",
                "key": "org/ckan/resources/other-resource/secret.csv",
                "url": "forest.csv",
            }
        ],
    }
    with pytest.raises(ValidationError):
        zip_targets_for_package(
            package,
            ["res-1"],
            ["org/ckan/resources/other-resource/secret.csv"],
        )


def test_zip_targets_reject_a_resource_from_another_dataset():
    package = {"id": "dataset-1", "resources": []}
    with pytest.raises(ValidationError):
        zip_targets_for_package(
            package,
            ["someone-elses-resource"],
            ["org/ckan/resources/someone-elses-resource/secret.csv"],
        )


def test_zip_targets_allow_a_gfw_tile_for_the_stored_dataset():
    package = {
        "resources": [
            {
                "id": "res-2",
                "url_type": "data-api-dataset",
                "data_api_dataset_id": "gfw",
                "data_api_version": "v1",
            }
        ]
    }
    other = GFW_URL.replace("/dataset/gfw/", "/dataset/other/")
    assert zip_targets_for_package(package, ["res-2"], [GFW_URL, other]) == [GFW_URL]


def test_zip_targets_reject_an_unrelated_url():
    package = {
        "resources": [
            {"id": "res-1", "url": "https://cdn.example.com/forest.csv"},
        ]
    }
    with pytest.raises(ValidationError):
        zip_targets_for_package(
            package, ["res-1"], ["http://169.254.169.254/latest/meta-data"]
        )


@pytest.mark.usefixtures("with_plugins", "clean_db")
def test_prefect_download_zipped_hides_private_datasets():
    organization = factories.Organization()
    dataset = _dataset(organization["id"], private=True)

    with pytest.raises(NotAuthorized):
        get_action("prefect_download_zipped")(
            _anon_context(),
            {
                "dataset_id": dataset["id"],
                "email": "reader@example.com",
                "keys": ["https://evil.example/secret"],
            },
        )


@pytest.mark.usefixtures("with_plugins", "clean_db")
def test_prefect_download_zipped_ignores_caller_keys():
    factories.Sysadmin(name="ckan_admin")
    organization = factories.Organization()
    dataset = _dataset(organization["id"])
    resource = factories.Resource(
        package_id=dataset["id"],
        url="https://cdn.example.com/forest.csv",
    )
    injected = "http://169.254.169.254/latest/meta-data"

    toolkit.config["ckanext.wri.prefect_url"] = "http://prefect.test/"
    toolkit.config["ckanext.wri.datapusher_deployment_name"] = "test-deploy"

    with mock.patch(
        "ckanext.wri.logic.action.datapusher_download_zip.uploader.BaseS3Uploader"
    ) as s3_cls, mock.patch(
        "ckanext.wri.logic.action.datapusher_download_zip.requests.get"
    ) as get_mock, mock.patch(
        "ckanext.wri.logic.action.datapusher_download_zip.requests.post"
    ) as post_mock:
        s3_cls.return_value.get_signed_url_to_key.side_effect = Exception("no cache")
        get_mock.return_value.ok = True
        get_mock.return_value.json.return_value = {"id": "deployment-id"}
        post_mock.return_value.ok = True
        post_mock.return_value.status_code = 200
        post_mock.return_value.json.return_value = {"id": "run-id"}

        result = get_action("prefect_download_zipped")(
            _anon_context(),
            {
                "dataset_id": dataset["id"],
                "email": "reader@example.com",
                "resource_ids": [resource["id"]],
                "keys": [
                    "https://cdn.example.com/forest.csv",
                    injected,
                    "org/ckan/resources/other/secret.csv",
                ],
            },
        )

    assert result is True
    body = json.loads(post_mock.call_args.kwargs["data"])
    assert body["parameters"]["keys"] == ["https://cdn.example.com/forest.csv"]
    payload = json.dumps(body)
    assert injected not in payload
    assert "secret.csv" not in payload
