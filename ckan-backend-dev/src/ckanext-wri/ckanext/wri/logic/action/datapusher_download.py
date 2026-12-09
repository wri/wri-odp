from ckan.types import Context, Any
import ckan.lib.helpers as h
import ckan.plugins as p
from ckan.common import config
import ckan.logic as logic
import ckanext.s3filestore.uploader as uploader
from ckan.lib.mailer import mail_recipient
from ckan.common import config
from .datapusher_download_zip import  fetch_dataset_entity, get_admin_emails_for_dataset, ERROR_EMAIL_HTML_ADMIN

import datetime
import re
import requests
from urllib.parse import urljoin
import json

import logging
log = logging.getLogger(__name__)

# Resource ids are interpolated into a statement the worker runs with a
# sysadmin token. Only an unquoted identifier is accepted.
_RESOURCE_ID = re.compile(r"^[A-Za-z0-9_-]{1,128}$")
_DOWNLOAD_FORMATS = {"CSV", "XLSX", "XML", "TSV", "JSON", "GeoJSON", "SHP", "KML"}
_DOWNLOAD_PROVIDERS = {"datastore", "rw"}


def datastore_download_sql(resource_id: str) -> str:
    """SELECT of one datastore table, built from the stored resource id."""
    if not isinstance(resource_id, str) or not _RESOURCE_ID.fullmatch(resource_id):
        raise p.toolkit.ValidationError({"resource_id": ["Invalid resource id"]})
    return 'SELECT * FROM "{}"'.format(resource_id)


# TODO: rename this file
def download_request(context: Context, data_dict: dict[str, Any]):
    log.info("Starting download task")
    format = data_dict.get("format")
    res_id = data_dict.get("resource_id")
    provider = data_dict.get("provider")
    email = data_dict.get("email")
    rw_id = data_dict.get("rw_id")
    carto_account = data_dict.get("carto_account")

    if (
        not isinstance(format, str)
        or not isinstance(res_id, str)
        or not isinstance(provider, str)
        or format not in _DOWNLOAD_FORMATS
        or provider not in _DOWNLOAD_PROVIDERS
    ):
        raise p.toolkit.ValidationError({"message": "Invalid parameters"})

    try:
        p.toolkit.check_access("prefect_download_from_store", context, data_dict)
        resource_dict = p.toolkit.get_action("resource_show")(
            context,
            {
                "id": res_id,
            },
        )
    except logic.NotFound:
        return False

    # Caller SQL is ignored. The privileged worker must only read this resource.
    res_id = resource_dict["id"]
    sql = datastore_download_sql(res_id)

    res_last_modified = resource_dict.get("metadata_modified")
    filename = (res_id + "-" + res_last_modified + "." + format).lower()
    download_filename = resource_dict.get("title") or resource_dict.get("name") or resource_dict.get("id") or "file"
    download_filename += ".{}".format(format.lower())

    s3 = uploader.BaseS3Uploader()

    cached_file_url = None
    try:
        cached_file_url = s3.get_signed_url_to_key("_downloads_cache/" + filename,
                                                   extra_params={"ResponseContentDisposition": 'attachment; filename="{}"'.format(download_filename)})
    except Exception as e:
        log.error(e)

    resource_title = resource_dict.get("title", resource_dict.get("name"))

    if cached_file_url:
        log.info("File is cached")
        send_email([email], cached_file_url, download_filename)
        return True

    prefect_url: str = config.get("ckanext.wri.prefect_url")
    deployment_name: str = config.get("ckanext.wri.datapusher_deployment_name")

    task = {
        "entity_id": res_id,
        "entity_type": "resource",
        "task_type": "download",
        "last_updated": str(datetime.datetime.utcnow()),
        "state": "submitting",
        "key": format,
        "value": "{}",
        "error": "{}",
    }

    dataset_rslt = fetch_dataset_entity({
        "entity_id": res_id,
        "entity_type": "resource"
    })
    dataset_id = dataset_rslt.get("id")
    admin_email= get_admin_emails_for_dataset(dataset_id)

    value = {}
    if admin_email:
        value["admin_emails"] = admin_email
    
    if email:
        value["emails"] = [email]

    task["value"] = json.dumps(value)


    try:
        existing_task = p.toolkit.get_action("task_status_show")(
            context,
            {"entity_id": res_id, "task_type": "download", "key": format},
        )
        stale_time = 30
        assume_task_stale_after = datetime.timedelta(
            seconds=stale_time
        )
        if existing_task.get("state") == "pending":
            existing_task_values = json.loads(existing_task.get('value'));

            if existing_task_values:
                existing_task_emails = existing_task_values.get('emails')

                update_emails = False

                if existing_task_emails:
                    if email not in existing_task_emails:
                        existing_task_emails.append(email)
                        update_emails = True
                else:
                    existing_task_emails = [email]
                    update_emails = True

                if update_emails:
                    existing_task_values['emails'] = existing_task_emails
                    existing_task_values["admin_emails"] = admin_email
                    existing_task['value'] = json.dumps(existing_task_values)
                    p.toolkit.get_action("task_status_update")({ "ignore_auth": True }, existing_task)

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
    api_token = p.toolkit.get_action('api_token_create')({"ignore_auth": True}, {"user": "ckan_admin", "name": "datapusher"}).get('token')

    try:
        deployment_resp = requests.get(
            urljoin(prefect_url, f"api/deployments/name/convert-store-to-file/{deployment_name}")
        )
        deployment = deployment_resp.json()

        if not deployment_resp.ok or "id" not in deployment:
            error_msg = deployment.get("detail") or deployment.get("message") or str(deployment)
            log.error("Prefect deployment 'convert-store-to-file/%s' not found: %s", deployment_name, error_msg)
            raise p.toolkit.ValidationError({
                "message": f"Prefect deployment not found: {error_msg}",
            })

        deployment_id = deployment["id"]
        r = requests.post(
            urljoin(prefect_url, f"api/deployments/{deployment_id}/create_flow_run"),
            headers={"Content-Type": "application/json"},
            timeout=60,
            data=json.dumps(
                {
                    "parameters": {
                        "api_key": api_token,
                        "resource_id": res_id,
                        "task_id": task.get("id"),
                        "provider": provider,
                        "sql": sql,
                        "rw_id": rw_id,
                        "carto_account": carto_account,
                        "filename": filename,
                        "format": format,
                        "download_filename": download_filename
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
        task["last_updated"] = (str(datetime.datetime.utcnow()),)
        p.toolkit.get_action("task_status_update")(context, task)
        dataset_rslt = fetch_dataset_entity({
            "entity_id": res_id,
            "entity_type": "resource"
        })
        dataset_name = dataset_rslt.get("id")
        dataset_team = dataset_rslt.get("organization", {}).get("title")
        send_error([email],admin_email, resource_title,dataset_team, dataset_name)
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
        task["last_updated"] = (str(datetime.datetime.utcnow()),)
        p.toolkit.get_action("task_status_update")(context, task)
        dataset_rslt = fetch_dataset_entity({
            "entity_id": res_id,
            "entity_type": "resource"
        })
        dataset_name = dataset_rslt.get("id")
        dataset_team = dataset_rslt.get("organization", {}).get("title")
        send_error([email],admin_email, resource_title,dataset_team, dataset_name)
        raise p.toolkit.ValidationError(error)

    value = {"job_id": r.json()["id"]}
    value["admin_emails"] = admin_email
    if email:
        value["emails"] = [email]

    value["download_filename"] = download_filename

    task["value"] = json.dumps(value)
    task["state"] = "pending"
    task["last_updated"] = (str(datetime.datetime.utcnow()),)
    p.toolkit.get_action("task_status_update")(context, task)

    return True


def download_callback(context: Context, data_dict: dict[str, Any]):
    task_id = data_dict.get("task_id")
    entity_id = data_dict.get("entity_id")
    key = data_dict.get("key")
    task = p.toolkit.get_action("task_status_show")(
        context,
        {"id": task_id, "entity_id": entity_id, "task_type": "download",
         "key": key},
    )

    log.info("Download callback...")

    if not task:
        raise logic.NotFound("Task not found")

    state = data_dict.get("state")
    error = data_dict.get("error")

    task["state"] = state
    task["error"] = json.dumps(error)
    task["last_updated"] = (str(datetime.datetime.utcnow()),)
    p.toolkit.get_action("task_status_update")(context, task)

    value = json.loads(task["value"])
    emails = value.get("emails", [])
    admin_email = value.get("admin_emails", [])
    download_filename = value.get("download_filename")

    log.info("Preparing to send email...")

    if state == "complete":
        url = data_dict.get("url")
        send_email(emails, url, download_filename)
    else:
        dataset_rslt = fetch_dataset_entity({
            "entity_id": entity_id,
            "entity_type": "resource"
        })
        dataset_name = dataset_rslt.get("id")
        dataset_team = dataset_rslt.get("organization", {}).get("title")
        send_error(emails,admin_email, download_filename,dataset_team, dataset_name)
        log.error(error)


FILE_EMAIL_HTML = '''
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

'''


def send_email(emails: list[str], url: str, download_filename: str):
    log.info("Sending email with file")
    odp_url = config.get('ckanext.wri.odp_url')
    for email in emails:
        log.info(email)
        mail_recipient("", email,
                       "WRI - Your file is ready ({})".format(download_filename),
                       "",
                       FILE_EMAIL_HTML.format(url, download_filename, odp_url, odp_url)
                       )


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


def send_error(emails: list[str], admin_emails, resource_title, dataset_team, dataset_name):
    odp_url = config.get('ckanext.wri.odp_url')
    for email in emails:
        mail_recipient("", email,
                       "WRI - Failed to process file ({})".format(resource_title),
                       "",
                       ERROR_EMAIL_HTML.format(dataset_name,odp_url,dataset_name,odp_url, odp_url),
                       )

    for email in admin_emails:
        mail_recipient("", email,
                       "WRI - Failed to process file ({})".format(resource_title),
                       "",
                       ERROR_EMAIL_HTML_ADMIN.format(dataset_name,odp_url,dataset_name,dataset_team),
                       )