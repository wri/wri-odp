import os
import tempfile
import boto3
import zipfile
from config import config
import shutil
import random
import string
import time
from tqdm import tqdm

from prefect import task, get_run_logger, variables
from tasks.zip_guard import UnsafeZipKey, archive_entry_label, pinned_get, validated_zip_key
from urllib.parse import urljoin, urlsplit

s3_config = config.get("S3_CONFIG")

# Function to download an object from S3
def download_from_s3(bucket_name, key, temp_dir):
    local_path = os.path.join(temp_dir, os.path.basename(key))
    # For AWS the key from CKAN already includes the full path within the bucket.
    # The old code stripped owner_org for Minio, but uploads now include it too.
    _key = key
    print(f"[S3 DOWNLOAD] bucket={bucket_name!r} original_key={key!r} resolved_key={_key!r}", flush=True)
    s3 = boto3.client(
        "s3",
        endpoint_url=(
            "http://minio:9000"
            if s3_config.get("S3_ACCESS_KEY_ID") == "minioadmin"
            else None
        ),
        aws_access_key_id=s3_config.get("S3_ACCESS_KEY_ID"),
        aws_secret_access_key=s3_config.get("S3_SECRET_KEY_ID"),
        region_name=s3_config.get("S3_BUCKET_REGION"),
    )
    s3.download_file(bucket_name, _key, local_path)
    return local_path

def download_from_url(url, temp_dir):
    url = validated_zip_key(url)
    local_filename = urlsplit(url).path.rsplit("/", 1)[-1] or "download"
    # Tile URLs share a path such as /download/geotiff and differ only by query
    # string, so each download needs its own file. The zip entry is this
    # basename, so keep the end of the name and its extension.
    fd, local_path = tempfile.mkstemp(
        prefix="download-",
        suffix="-{}".format(archive_entry_label(local_filename)),
        dir=temp_dir,
    )
    os.close(fd)
    start_time = time.time()

    current = url
    response = None
    for _hop in range(4):
        headers = {}
        host = (urlsplit(current).hostname or "").lower()
        if host == "data-api.globalforestwatch.org":
            headers["x-api-key"] = variables.get("gfw_api_key")
        # pinned_get connects to the address it just resolved. Redirects are
        # checked again, so a later hop cannot retarget the connection.
        response = pinned_get(current, headers=headers, timeout=120)
        if response.status_code in (301, 302, 303, 307, 308):
            location = response.headers.get("Location")
            response.close()
            if not location:
                raise UnsafeZipKey("Rejected download target")
            current = urljoin(current, location)
            response = None
            continue
        break
    if response is None:
        raise UnsafeZipKey("Rejected download target")
    with response as r:
        r.raise_for_status()
        total_size = int(r.headers.get("content-length", 0))
        print(
            "Downloading",
            local_filename,
            "with size",
            total_size,
            "bytes",
            "From",
            url,
        )
        with open(local_path, "wb") as f:
            for chunk in r.iter_content(chunk_size=8192):
                if chunk:
                    f.write(chunk)
    print("--- %s seconds ---" % (time.time() - start_time))
    print("Downloaded file to", local_path)
    return local_path

# Function to zip files
def zip_files(files, zip_file_name):
    with zipfile.ZipFile(zip_file_name, "w") as zipf:
        for file in files:
            zipf.write(file, os.path.basename(file))

@task(retries=3, retry_delay_seconds=15)
def request_data(input: dict):
    key = validated_zip_key(input["key"])
    temp_dir = input["temp_dir"]
    if key.startswith("https://"):
        return download_from_url(key, temp_dir)
    return download_from_s3(s3_config.get("S3_BUCKET_NAME"), key, temp_dir)

def download_keys(keys: list[str], filename: str, temp_dir):
    logger = get_run_logger()
    downloaded_files = []
    logger.info("Zipping data...")
    possible_inputs = [
        {"key": key, "temp_dir": temp_dir}
        for key in keys
    ]
    futures = request_data.map(possible_inputs)
    return [f.result() for f in futures]
