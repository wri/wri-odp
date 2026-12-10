from ckan.types import Context, Any
import ckan.lib.helpers as h
import ckan.plugins as p
from ckan.common import config
import ckan.logic as logic
import ckanext.s3filestore.uploader as uploader
from ckan.lib.mailer import mail_recipient
from ckan.common import config

import datetime
import os
import re
import requests
from urllib.parse import quote, urljoin
import json
import hashlib

import logging

log = logging.getLogger(__name__)

def calculate_md5(input_string):
    md5_hash = hashlib.md5()
    md5_hash.update(input_string.encode("utf-8"))
    return md5_hash.hexdigest()


def check_for_existing_file_in_s3(filename: str, download_filename: str):
    s3 = uploader.BaseS3Uploader()
    cached_file_url = None
    try:
        cached_file_url = s3.get_signed_url_to_key(
            "_downloads_cache/" + filename,
            extra_params={
                "ResponseContentDisposition": 'attachment; filename="{}"'.format(
                    download_filename
                )
            },
        )
    except Exception as e:
        log.error(e)
    return cached_file_url


def build_filename(dataset_id: str, keys: list[str]) -> str:
    sorted_keys = sorted(keys)
    name = f"{dataset_id}-{','.join(sorted_keys)}"
    return calculate_md5(name)


def build_download_filename(dataset_id: str, context) -> str:
    try:
        dataset_dict = p.toolkit.get_action("package_show")(
            context,
            {
                "id": dataset_id,
            },
        )
        download_filename = (
            dataset_dict.get("name")
            or dataset_dict.get("title")
            or dataset_dict.get("id")
            or "file"
        )
        if not download_filename.lower().endswith('.zip'):
            download_filename = download_filename + '.zip'
        return download_filename
    except logic.NotFound:
        return False



def get_admin_emails_for_dataset(dataset_id: str) -> list[str]:
    package = p.toolkit.get_action("package_show")(
        {"ignore_auth": True}, {"id": dataset_id}
    )
    organization = package.get("organization", None)
    admin_email = []
    if organization:
        organization = organization.get("name")
        org = p.toolkit.get_action("organization_show")(
            {"ignore_auth": True}, {"id": organization, "include_users": True}
        )
        users = org.get("users", [])
        if users:
            for user in users:
                if user.get("capacity") == "admin":
                    users_obj = p.toolkit.get_action("user_show")(
                        {"ignore_auth": True}, {"id": user.get("id")}
                    )
                    if users_obj.get("email", False):
                        admin_email.append(users_obj.get("email"))
    return admin_email

_S3_KEY = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,1023}$")
_GFW_PART = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_TILE_PART = re.compile(r"^[A-Za-z0-9._-]{1,128}$")
_VERSION_IN_TILE = re.compile(r"/[^/]+/(v\d[^/]*)/raster/")
_GFW_DOWNLOAD = re.compile(
    r"^https://data-api\.globalforestwatch\.org/dataset/"
    r"(?P<dataset>[A-Za-z0-9._-]{1,128})/"
    r"(?P<version>[A-Za-z0-9._-]{1,128})/download/"
    r"(?P<fmt>[A-Za-z0-9._-]{1,128})"
    r"\?grid=(?P<grid1>[A-Za-z0-9._-]{1,128})/(?P<grid2>[A-Za-z0-9._-]{1,128})"
    r"&tile_id=(?P<tile>[A-Za-z0-9._-]{1,128})"
    r"&pixel_meaning=(?P<pixel>[A-Za-z0-9._-]{1,128})$"
)
_BLOCKED_HOSTS = {
    "localhost",
    "metadata",
    "metadata.google.internal",
    "minio",
    "host.docker.internal",
}


def _metadata_value(record, key):
    if not isinstance(record, dict):
        return None
    value = record.get(key)
    if value not in (None, ""):
        return value
    extras = record.get("extras")
    if isinstance(extras, dict) and extras.get(key) not in (None, ""):
        return extras.get(key)
    if isinstance(extras, list):
        for extra in extras:
            if isinstance(extra, dict) and extra.get("key") == key and extra.get("value") not in (None, ""):
                return extra.get("value")
    return None


_KEY_SEGMENT = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,200}$")
# sign-s3 writes `{slug}-{8 hex}.{ext}`. slugify keeps a leading hyphen, and a
# 240-character basename plus the suffix and extension is 266 characters.
_FILE_NAME = re.compile(r"^[A-Za-z0-9-][A-Za-z0-9._-]{0,265}$")


def _safe_s3_key(key) -> bool:
    return (
        isinstance(key, str)
        and ".." not in key
        and not key.startswith("/")
        and not key.startswith("_downloads_cache")
        and "\\" not in key
        and "//" not in key
        and "://" not in key
        and _S3_KEY.fullmatch(key) is not None
    )


def _resource_object_key(key, resource_id) -> bool:
    """True when the object lives under this resource's storage prefix."""
    if not isinstance(resource_id, str) or not _safe_s3_key(key):
        return False
    parts = key.split("/")
    try:
        marker = parts.index("resources")
    except ValueError:
        return False
    if len(parts) != marker + 3 or parts[marker + 1] != resource_id:
        return False
    filename = parts[-1]
    prefix = parts[:marker]
    if not filename or _FILE_NAME.fullmatch(filename) is None:
        return False
    if len(prefix) > 4:
        return False
    return all(_KEY_SEGMENT.fullmatch(part) for part in prefix)


def _safe_https_url(url) -> bool:
    if (
        not isinstance(url, str)
        or len(url) > 2048
        or "\x00" in url
        or any(char.isspace() for char in url)
    ):
        return False
    parts = urljoin_parts(url)
    return parts is not None


def urljoin_parts(url):
    from urllib.parse import urlsplit
    import ipaddress

    parts = urlsplit(url)
    host = (parts.hostname or "").lower().rstrip(".")
    if (
        parts.scheme != "https"
        or parts.username
        or parts.password
        or parts.port not in (None, 443)
        or not host
        or "." not in host
        or host in _BLOCKED_HOSTS
        or host.endswith(".internal")
        or host.endswith(".local")
        or ".." in parts.path.split("/")
    ):
        return None
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        literal = None
    if literal is not None and not literal.is_global:
        return None
    return parts


def _gfw_download_url(tile_path, dataset_id, version):
    if (
        not isinstance(tile_path, str)
        or not isinstance(dataset_id, str)
        or not isinstance(version, str)
        or _GFW_PART.fullmatch(dataset_id) is None
        or _GFW_PART.fullmatch(version) is None
    ):
        return None
    parts = tile_path.split("/")
    if len(parts) < 12:
        return None
    filename, fmt, pixel, grid2, grid1 = parts[-1], parts[-2], parts[-3], parts[-4], parts[-5]
    if not all(_TILE_PART.fullmatch(part) for part in (filename, fmt, pixel, grid2, grid1)):
        return None
    tile_id = filename.rsplit(".", 1)[0]
    if not tile_id or tile_id == filename:
        return None
    return (
        "https://data-api.globalforestwatch.org/dataset/{}/{}/download/{}"
        "?grid={}/{}&tile_id={}&pixel_meaning={}"
    ).format(
        quote(dataset_id, safe=""),
        quote(version, safe=""),
        quote(fmt, safe=""),
        quote(grid1, safe=""),
        quote(grid2, safe=""),
        quote(tile_id, safe=""),
        quote(pixel, safe=""),
    )


def _version_from_tile(tile_path):
    if not isinstance(tile_path, str):
        return None
    match = _VERSION_IN_TILE.search(tile_path)
    if not match:
        return None
    version = match.group(1)
    if _GFW_PART.fullmatch(version) is None:
        return None
    return version


def _stored_tiles(resource):
    raw = _metadata_value(resource, "data_api_tiles")
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            return []
    if not isinstance(raw, list):
        return []
    return [tile for tile in raw if isinstance(tile, str)]


def _gfw_urls_for_resource(resource):
    dataset_id = _metadata_value(resource, "data_api_dataset_id")
    if not isinstance(dataset_id, str):
        return []
    stored_version = _metadata_value(resource, "data_api_version")
    urls = []
    for tile in _stored_tiles(resource):
        version = stored_version if isinstance(stored_version, str) and stored_version.strip() else _version_from_tile(tile)
        if isinstance(version, str):
            version = version.strip()
        url = _gfw_download_url(tile, dataset_id.strip(), version)
        if url:
            urls.append(url)
    return urls


def _reconstruct_s3_key(resource, package):
    raw_url = _metadata_value(resource, "url")
    if not isinstance(raw_url, str) or not raw_url:
        return None
    filename = raw_url
    if filename.startswith("http"):
        parts = filename.split("/download/")
        filename = parts[1] if len(parts) == 2 else filename.rsplit("/", 1)[-1]
    if not filename or "/" in filename or "\\" in filename or ".." in filename:
        return None
    storage_path_prefix = config.get("ckanext.s3filestore.aws_storage_path", "") or ""
    storage_path = os.path.join(storage_path_prefix, "resources") if storage_path_prefix else "resources"
    resource_id = resource.get("id")
    if not isinstance(resource_id, str) or not resource_id:
        return None
    filepath = os.path.join(storage_path, resource_id, filename)
    owner_org = package.get("owner_org") if isinstance(package, dict) else None
    if owner_org:
        filepath = os.path.join(str(owner_org), filepath)
    return filepath


def _gfw_url_matches_resource(url, resource):
    """A caller tile URL is kept only for this resource's GFW dataset."""
    if not isinstance(url, str):
        return False
    match = _GFW_DOWNLOAD.fullmatch(url)
    if not match:
        return False
    dataset_id = _metadata_value(resource, "data_api_dataset_id")
    if not isinstance(dataset_id, str) or match.group("dataset") != dataset_id.strip():
        return False
    version = _metadata_value(resource, "data_api_version")
    if isinstance(version, str) and version.strip() and match.group("version") != version.strip():
        return False
    tiles = _stored_tiles(resource)
    if tiles:
        return url in _gfw_urls_for_resource(resource)
    return True


def targets_for_resource(resource, package):
    """Download targets stored on one resource. Caller-supplied keys are not used."""
    if not isinstance(resource, dict):
        return []
    url_type = _metadata_value(resource, "url_type") or _metadata_value(resource, "type") or ""
    if not isinstance(url_type, str):
        url_type = ""
    url_type = url_type.lower()
    if url_type == "data-api-dataset":
        return _gfw_urls_for_resource(resource)

    if url_type == "upload" or _metadata_value(resource, "key"):
        resource_id = resource.get("id")
        stored_key = _metadata_value(resource, "key")
        if stored_key:
            if _resource_object_key(stored_key, resource_id):
                return [stored_key]
            return []
        reconstructed = _reconstruct_s3_key(resource, package)
        if _resource_object_key(reconstructed, resource_id):
            return [reconstructed]
        return []

    url = _metadata_value(resource, "url")
    if _safe_https_url(url):
        return [url]
    return []


def zip_targets_for_package(package, resource_ids, requested_keys):
    """Keys the worker may fetch for this dataset.

    A requested key is kept only when it is identical to a target stored on a
    resource of this package. Resource ids must belong to the package.
    """
    resources = package.get("resources") if isinstance(package, dict) else None
    if not isinstance(resources, list):
        resources = []
    by_id = {}
    for resource in resources:
        if isinstance(resource, dict) and isinstance(resource.get("id"), str):
            by_id[resource["id"]] = resource

    if resource_ids:
        selected = []
        for resource_id in resource_ids:
            resource = by_id.get(resource_id)
            if resource is None:
                raise p.toolkit.ValidationError(
                    {"resource_ids": ["Resource is not part of this dataset"]}
                )
            selected.append(resource)
    else:
        selected = list(by_id.values())

    allowed = []
    allowed_set = set()
    for resource in selected:
        for target in targets_for_resource(resource, package):
            if target not in allowed_set:
                allowed.append(target)
                allowed_set.add(target)

    if requested_keys:
        selected_keys = []
        for key in requested_keys:
            if key in allowed_set or any(
                _gfw_url_matches_resource(key, resource) for resource in selected
            ):
                selected_keys.append(key)
        if not selected_keys:
            raise p.toolkit.ValidationError(
                {"keys": ["No requested file belongs to this dataset"]}
            )
        return selected_keys
    if not allowed:
        raise p.toolkit.ValidationError(
            {"message": "This dataset has no downloadable files"}
        )
    return allowed


def _string_list(value, field):
    if value is None:
        return []
    if not isinstance(value, list) or any(not isinstance(item, str) or not item for item in value):
        raise p.toolkit.ValidationError({field: ["Invalid value"]})
    return value


def zipped_download_request(context: Context, data_dict: dict[str, Any]):
    prefect_url: str = config.get("ckanext.wri.prefect_url")
    deployment_name: str = config.get("ckanext.wri.datapusher_deployment_name")

    dataset_id = data_dict.get("dataset_id")
    email = data_dict.get("email")
    requested_keys = _string_list(data_dict.get("keys"), "keys")
    resource_ids = _string_list(data_dict.get("resource_ids"), "resource_ids")

    if not isinstance(dataset_id, str) or not dataset_id or not isinstance(email, str) or not email:
        raise p.toolkit.ValidationError({"message": "Missing parameters"})
    if not requested_keys and not resource_ids:
        raise p.toolkit.ValidationError({"message": "Missing parameters: keys or resource_ids required"})

    try:
        p.toolkit.check_access("prefect_download_zipped", context, data_dict)
        package = p.toolkit.get_action("package_show")(context, {"id": dataset_id})
    except logic.NotFound:
        return False

    # Caller keys are ignored unless they exactly match a file stored on this
    # dataset. The worker must not receive an arbitrary S3 key or URL.
    dataset_id = package.get("id") or dataset_id
    keys = zip_targets_for_package(package, resource_ids, requested_keys)

    filename = build_filename(dataset_id, keys)
    download_filename = build_download_filename(dataset_id, context)

    cached_file_url = check_for_existing_file_in_s3(f"{filename}.zip", download_filename)
    if cached_file_url:
        send_email([email], cached_file_url, download_filename)
        return True

    task = {
        "entity_id": dataset_id,
        "entity_type": "dataset",
        "task_type": "download_zipped",
        "last_updated": str(datetime.datetime.utcnow()),
        "state": "submitting",
        "key": filename,
        "value": "{}",
        "error": "{}", 
    }

    admin_email = get_admin_emails_for_dataset(dataset_id)

    dataset_rslt = fetch_dataset_entity({"entity_id": dataset_id, "entity_type": "dataset"})
    dataset_name = dataset_rslt.get("name") or dataset_id
    dataset_team = (dataset_rslt.get("organization") or {}).get("title") or ""

    value = {}
    if admin_email:
        value["admin_emails"] = admin_email
    
    if email:
        value["emails"] = [email]

    task["value"] = json.dumps(value)

    try:
        existing_task = p.toolkit.get_action("task_status_show")(
            context,
            {
                "entity_id": dataset_id,
                "entity_type": "dataset",
                "task_type": "download_zipped",
                "key": filename,
            },
        )
        stale_time = 30
        assume_task_stale_after = datetime.timedelta(seconds=stale_time)
        if existing_task.get("state") == "pending":
            existing_task_values = json.loads(existing_task.get("value"))

            if existing_task_values:
                existing_task_emails = existing_task_values.get("emails")

                update_emails = False

                if existing_task_emails:
                    if email not in existing_task_emails:
                        existing_task_emails.append(email)
                        update_emails = True
                else:
                    existing_task_emails = [email]
                    update_emails = True

                if update_emails:
                    existing_task_values["emails"] = existing_task_emails
                    if admin_email:
                        existing_task_values["admin_emails"] = admin_email
                    existing_task["value"] = json.dumps(existing_task_values)
                    p.toolkit.get_action("task_status_update")(
                        {"ignore_auth": True}, existing_task
                    )

            updated = datetime.datetime.strptime(
                existing_task["last_updated"], "%Y-%m-%dT%H:%M:%S.%f"
            )
            time_since_last_updated = datetime.datetime.utcnow() - updated
            if time_since_last_updated > assume_task_stale_after:
                # it's been a while since the job was last updated - it's more
                # likely something went wrong with it and the state wasn't
                # updated than its still in progress. Let it be restarted.
                log.info(
                    "A pending task was found %r, but it is only %s hours" " old",
                    existing_task["id"],
                    time_since_last_updated,
                )
            else:
                log.info(
                    "A pending task was found %s for this resource, so "
                    "skipping this duplicate task",
                    existing_task["id"],
                )
                return False
        task["id"] = existing_task["id"]
    except logic.NotFound:
        pass

    context["ignore_auth"] = True
    context.update(
        {"session": context["model"].meta.create_local_session()}  # type: ignore
    )

    # TODO: is that right?
    api_token = p.toolkit.get_action("api_token_create")(
        {"ignore_auth": True}, {"user": "ckan_admin", "name": "datapusher"}
    ).get("token")

    try:
        deployment_resp = requests.get(
            urljoin(
                prefect_url,
                f"api/deployments/name/download-resources-zipped/{deployment_name}",
            )
        )
        deployment = deployment_resp.json()

        if not deployment_resp.ok:
            error_msg = deployment.get("detail") or deployment.get("message") or str(deployment)
            raise p.toolkit.ValidationError({
                "message": f"Prefect deployment not found: {error_msg}",
                "details": f"Ensure the 'download-resources-zipped/{deployment_name}' deployment exists in Prefect.",
            })

        deployment_id = deployment.get("id")
        if not deployment_id:
            raise p.toolkit.ValidationError({
                "message": "Prefect returned invalid deployment response (missing id).",
                "details": str(deployment)[:500],
            })
        r = requests.post(
            urljoin(prefect_url, f"api/deployments/{deployment_id}/create_flow_run"),
            headers={"Content-Type": "application/json"},
            timeout=60,
            data=json.dumps(
                {
                    "parameters": {
                        "api_key": api_token,
                        "task_id": task.get("id"),
                        "dataset_id": dataset_id,
                        "keys": keys,
                        "filename": filename,
                        "download_filename": download_filename,
                    },
                    "state": {"type": "SCHEDULED", "state_details": {}},
                }
            ),
        )
    except requests.exceptions.ConnectionError as e:
        error: dict[str, Any] = {
            "message": "Could not connect to DataPusher.",
            "details": str(e),
        }
        task["error"] = json.dumps(error)
        task["state"] = "error"
        task["last_updated"] = str(datetime.datetime.utcnow())
        p.toolkit.get_action("task_status_update")(context, task)
        send_error([email], admin_email, "Zipped data", dataset_team, dataset_name)
        raise p.toolkit.ValidationError(error)

    try:
        r.raise_for_status()
    except requests.exceptions.HTTPError as e:
        m = "An Error occurred while sending the job: {0}".format(str(e))

        body = ""
        if e.response is not None:
            try:
                body = e.response.json()
                if body.get("error"):
                    m += " " + body["error"]
            except ValueError:
                body = e.response.text

        error = {"message": m, "details": body, "status_code": r.status_code}
        task["error"] = json.dumps(error)
        task["state"] = "error"
        task["last_updated"] = str(datetime.datetime.utcnow())
        p.toolkit.get_action("task_status_update")(context, task)
        send_error([email], admin_email, "Zipped data", dataset_team, dataset_name)
        raise p.toolkit.ValidationError(error)

    value = {"job_id": r.json()["id"]}

    if email:
        value["emails"] = [email]

    if admin_email:
        value["admin_emails"] = admin_email

    value["download_filename"] = download_filename

    task["value"] = json.dumps(value)
    task["state"] = "pending"
    task["last_updated"] = str(datetime.datetime.utcnow())
    p.toolkit.get_action("task_status_update")(context, task)

    return True


def zipped_download_callback(context: Context, data_dict: dict[str, Any]):
    entity_id = data_dict.get("entity_id")
    key = data_dict.get("key")
    task = p.toolkit.get_action("task_status_show")(
        context,
        {"entity_id": entity_id, "task_type": "download_zipped", "key": key},
    )

    if not task:
        raise logic.NotFound("Task not found")

    state = data_dict.get("state")
    error = data_dict.get("error")

    task["state"] = state
    task["error"] = json.dumps(error)
    task["last_updated"] = str(datetime.datetime.utcnow())
    p.toolkit.get_action("task_status_update")(context, task)

    value = json.loads(task["value"])
    emails = value.get("emails", [])
    admin_email = value.get("admin_emails", [])
    download_filename = value.get("download_filename")

    if state == "complete":
        url = data_dict.get("url")
        send_email(emails, url, download_filename)
    else:
        dataset_rslt = fetch_dataset_entity({
            "entity_id": entity_id,
            "entity_type": "dataset"
        })
        dataset_name = dataset_rslt.get("name")
        dataset_team = (dataset_rslt.get("organization") or {}).get("title") or ""
        send_error(emails, admin_email, download_filename or "Zipped data", dataset_team, dataset_name)
        log.error(error)

def send_error_callback(context: Context, data_dict: dict[str, Any]):
    entity_id = data_dict.get("entity_id")
    task_type = data_dict.get("task_type")
    key = data_dict.get("key")
    task = p.toolkit.get_action("task_status_show")(
        context,
        {"entity_id": entity_id, "task_type": task_type, "key": key},
    )

    if not task:
        raise logic.NotFound("Task not found")
    
    value = json.loads(task["value"])
    emails = value.get("emails", [])
    admin_emails = value.get("admin_emails", [])
    download_filename = value.get("download_filename")
    dataset_rslt = fetch_dataset_entity({
        "entity_id": entity_id,
        "entity_type": data_dict.get("entity_type", "dataset")
    })

    dataset_name = dataset_rslt.get("name")
    dataset_team = dataset_rslt.get("organization", {}).get("title")
    send_error(emails, admin_emails, download_filename,dataset_team, dataset_name)


def fetch_dataset_entity(data_dict):
    entity_id = data_dict.get("entity_id")
    entity_type = data_dict.get("entity_type")
    if entity_type == "dataset":
        dataset_dict = p.toolkit.get_action("package_show")(
            {"ignore_auth": True}, {"id": entity_id}
        )
        return dataset_dict
    else:
        resource_dict = p.toolkit.get_action("resource_show")(
            {"ignore_auth": True}, {"id": entity_id}
        )
        pkg_id = resource_dict.get("package_id")
        dataset_dict = p.toolkit.get_action("package_show")(
            {"ignore_auth": True}, {"id": pkg_id}
        )
        return dataset_dict
    


FILE_EMAIL_HTML = """
<html>
    <body>
        <p>The file you requested is ready. Click the link below to download it:</p>
        <br>
        <a target="_blank" href="{}">{}</a>
        <br>
        <br>
        <br>
        <a target="_blank" href="{}">{}</a>
    </body>
</html>

"""


def send_email(emails: list[str], url: str, download_filename: str):
    odp_url = config.get("ckanext.wri.odp_url")
    for email in emails:
        try:
            mail_recipient(
                "",
                email,
                "WRI - Your file is ready ({})".format(download_filename),
                "",
                FILE_EMAIL_HTML.format(url, download_filename, odp_url, odp_url),
            )
        except Exception as e:
            log.warning("Failed to send download email to %s: %s", email, e)


ERROR_EMAIL_HTML = """
<html>
    <body>
         <p>
         You recently requested the below data from the World Resources Institute Data Explorer. 
         Our systems encountered an error during the packaging of this data and we are unable to deliver your files at this time.
        </p>

        <b>
        {}
        </b>
        </br>
        <b>
        <a target="_blank" href="{}/datasets/{}">Dataset link</a>
        </b>

        <p>
        This may be a temporary issue but more likely represents some misconfiguration in our systems. 
        Please reach out to <a href="mailto:data@wri.org">data@wri.org</a> to request immediate support.
        </p>
        <br>
        <a target="_blank" href="{}">{}</a>
    </body>
</html>

"""


def send_error(emails: list[str], admin_emails, resource_title,dataset_team,dataset_name: str=None):
    odp_url = config.get("ckanext.wri.odp_url")
    datasetName = dataset_name if dataset_name else resource_title
    for email in emails:
        try:
            mail_recipient(
                "",
                email,
                "Your WRI data file could not be delivered ({})".format(datasetName),
                "",
                ERROR_EMAIL_HTML.format(datasetName,odp_url,datasetName,odp_url, odp_url),
            )
        except Exception as e:
            log.warning("Failed to send error email to %s: %s", email, e)

    for email in admin_emails:
        try:
            mail_recipient(
                "",
                email,
                "WRI data file could not be delivered to one of your users  ({})".format(dataset_name),
                "",
                ERROR_EMAIL_HTML_ADMIN.format(datasetName,odp_url,datasetName,dataset_team),
            )
        except Exception as e:
            log.warning("Failed to send admin error email to %s: %s", email, e)



ERROR_EMAIL_HTML_ADMIN = """
<html>
    <body>
         <p> 
        Hello,
        </p>
        <p>
        A user recently attempted to download the below data from the WRI Data Explorer. Due to an unspecified system error, we were unable to deliver the requested files to the user. 
        </p>

        
        <b>Dataset name</b>: {}
        
        </br>
        
        <b>Dataset link</b>: <a target="_blank" href="{}/datasets/{}">Dataset link</a>

        </br>

        <b>Team</b>: {}       

        <p>
       You are receiving this message because you are an administrator of the Team responsible for this dataset. 
       The delivery failure is likely due to a misconfiguration of the data in the Data Explorer. 
       If so, you may wish to investigate. You may also contact a SysAdmin for further assistance.
        </p>
        </br>
        Please note: the affected user has received an automated failure notification which directs them to contact <a href="mailto:data@wri.org">data@wri.org</a> if they require immediate support.
        
    </body>
</html>

"""
