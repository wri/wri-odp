from typing import Optional
from urllib.parse import urlsplit, urlunsplit
from prefect import flow, task, get_run_logger
from helpers import get_url, check_response
from tasks.sql_guard import (
    UnsafeDownloadSql,
    validated_carto_account,
    validated_download_sql,
)
import requests
import numpy as np

# NOTE: this only works for CartoDB layers
@task(retries=3, retry_delay_seconds=15)
def query_datastore(
    api_key: str,
    ckan_url: str,
    sql: str,
    provider: str,
    rw_id: str = "",
    carto_account: str = "",
    format: str = "",
    resource_id: str = "",
    table_name: str = "",
):
    logger = get_run_logger()

    # The API token can read every datastore table. Only the SELECT for the
    # table prefect_download_from_store authorized is executed. That table is
    # the resource id for datastore and the Resource Watch tableName for Carto.
    expected_table = table_name or resource_id
    try:
        sql = validated_download_sql(sql, expected_table)
        if provider == "rw":
            carto_account = validated_carto_account(carto_account)
    except UnsafeDownloadSql:
        logger.error("Rejected download SQL")
        raise

    if provider == "datastore":
        url = get_url("datastore_search_sql", ckan_url)
    elif provider == "rw":
        url = "https://{}.carto.com/api/v1/sql".format(carto_account)
    else:
        raise UnsafeDownloadSql("Rejected download provider")

    if format in ["GeoJSON", "SHP", "KML"]:
        sql = sql.replace(
            "SELECT *", "SELECT ST_ASGEOJSON(the_geom) as geometry, *", 1
        )
        logger.info("Downloading spatial resource")

    fetch_next_page = True
    current_page = 0
    results = []
    limit = 30000
    if provider == "rw":
        limit = 200

    headers = {}

    if provider == "datastore":
        headers = {"Authorization": api_key}

    while fetch_next_page:
        limited_sql = "{} LIMIT {:d} OFFSET {:d}".format(
            sql, limit, current_page * limit
        )
        logger.info("Fetching download page %s", current_page)

        if provider == "datastore":
            r = requests.post(url, json={"sql": limited_sql}, verify=True, headers=headers)
        else:
            r = requests.post(url, data={"q": limited_sql}, verify=True, headers=headers)

        check_response(r, url, "CKAN")

        new_results = r.json()["result" if provider == "datastore" else "rows"]

        if new_results:
            if provider == "datastore":
                new_records = new_results.get("records", [])
            else:
                new_records = new_results
            if len(new_records):
                results.extend(new_records)
            else:
                fetch_next_page = False
            current_page += 1
        else:
            fetch_next_page = False

    return results


def build_carto_url(connector_url: str):
    # Split the URL into components
    url_parts = urlsplit(connector_url)
    # Create a new tuple without the pathname
    new_url_parts = (url_parts.scheme, url_parts.netloc, "", "", "")
    # Join the components to form the new URL
    url = urlunsplit(new_url_parts)
    return url + "/api/v1/sql?q="


def build_feature_service(id: str):
    return "https://api.resourcewatch.org/v1/query/{}/".format(id) + "?sql="


def build_gfw(connector_url: str):
    return connector_url + "/query/json?sql="


def build_url(id: str, connector_url: str, provider: str, ckan_url: Optional[str] = ""):
    match provider:
        case "cartodb":
            return build_carto_url(connector_url)
        case "featureservice":
            return build_feature_service(id)
        case "gfw":
            return build_gfw(connector_url)
        case "datastore":
            return get_url("datastore_search_sql", ckan_url) + "?sql="


def get_values(provider: str, data: dict):
    match provider:
        case "cartodb":
            return data["rows"]
        case "gfw":
            return data["data"]
        case "featureservice":
            return data["data"]
        case "datastore":
            return data["result"].get("records", [])


@task(retries=3, retry_delay_seconds=15)
def request_data(input: dict):
    url = input["url"]
    provider = input["provider"]
    sql = input["sql"]
    offset = input["offset"]
    limit = input["limit"]
    logger = get_run_logger()
    limited_sql = sql + " LIMIT {} OFFSET {}".format(limit, offset)
    page_url = url + limited_sql
    logger.info(page_url)
    r = requests.get(page_url, verify=True, headers={})
    check_response(r, url, "CKAN")
    new_results = get_values(provider, r.json())
    return np.array(new_results)

def query_rw(id: str, sql: str, connector_url: str, provider: str, num_of_rows: int):
    limit = 1000
    url = build_url(id, connector_url, provider)
    offsets = [i * limit for i in range(num_of_rows // limit + 1)]
    possible_inputs = [
        {"url": url, "sql": sql, "provider": provider, "offset": offset, "limit": limit}
        for offset in offsets
    ]
    futures = request_data.map(possible_inputs)
    return [f.result() for f in futures]


def query_subset_datastore(id: str, sql: str, num_of_rows: int, ckan_url: str):
    limit = 9999
    url = build_url(id, "irrelevant", "datastore", ckan_url)
    offsets = [i * limit for i in range(num_of_rows // limit + 1)]
    possible_inputs = [
        {"url": url, "sql": sql, "provider": "datastore", "offset": offset, "limit": limit}
        for offset in offsets
    ]
    futures = request_data.map(possible_inputs)
    return [f.result() for f in futures]
