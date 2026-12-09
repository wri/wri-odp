"""Allow-list for objects the zip worker fetches with service credentials."""

import ipaddress
import re
import socket
from urllib.parse import urlsplit

_S3_KEY = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,1023}$")
_BLOCKED_HOSTS = {
    "localhost",
    "metadata",
    "metadata.google.internal",
    "minio",
    "host.docker.internal",
}


class UnsafeZipKey(ValueError):
    """The zip entry is not a stored dataset file or a public HTTPS URL."""


def _addresses_are_global(addresses) -> bool:
    if not addresses:
        return False
    for address in addresses:
        try:
            ip = ipaddress.ip_address(address)
        except ValueError:
            return False
        if not ip.is_global:
            return False
    return True


def _resolve_host(host: str):
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror:
        return []
    return [info[4][0] for info in infos]


def validated_zip_key(key: str, resolve=None) -> str:
    """Return key when it is a dataset object key or a public https URL.

    Cleartext URLs, other schemes, path traversal, the download cache, and
    hosts that resolve to a non-public address are rejected.
    """
    if (
        not isinstance(key, str)
        or not key
        or len(key) > 2048
        or "\x00" in key
        or any(char.isspace() for char in key)
    ):
        raise UnsafeZipKey("Rejected download target")

    lowered = key.lower()
    if lowered.startswith("https://"):
        parts = urlsplit(key)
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
            raise UnsafeZipKey("Rejected download target")
        try:
            literal = ipaddress.ip_address(host)
        except ValueError:
            literal = None
        if literal is not None and not literal.is_global:
            raise UnsafeZipKey("Rejected download target")
        if literal is None:
            addresses = (resolve or _resolve_host)(host)
            if not _addresses_are_global(addresses):
                raise UnsafeZipKey("Rejected download target")
        return key

    if "://" in lowered or lowered.startswith("http"):
        raise UnsafeZipKey("Rejected download target")
    if (
        ".." in key
        or key.startswith("/")
        or key.startswith("_downloads_cache")
        or "\\" in key
        or "//" in key
        or _S3_KEY.fullmatch(key) is None
    ):
        raise UnsafeZipKey("Rejected download target")
    return key
