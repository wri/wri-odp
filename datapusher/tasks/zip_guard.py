"""Allow-list for objects the zip worker fetches with service credentials."""

import http.client
import ipaddress
import re
import socket
import ssl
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


def _https_endpoint(url: str, resolve=None):
    """Return ``(ip, hostname, port)`` for a public HTTPS URL.

    The address comes from this lookup. Callers connect to it directly so a
    later DNS answer cannot move the connection onto a private network.
    """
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
        raise UnsafeZipKey("Rejected download target")
    port = parts.port or 443
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        literal = None
    if literal is not None:
        if not literal.is_global:
            raise UnsafeZipKey("Rejected download target")
        return str(literal), host, port
    addresses = (resolve or _resolve_host)(host)
    if not _addresses_are_global(addresses):
        raise UnsafeZipKey("Rejected download target")
    return addresses[0], host, port


def archive_entry_label(filename: str, limit: int = 40) -> str:
    """The end of a download name, so a shortened zip entry keeps its extension."""
    name = filename or "download"
    if len(name) <= limit:
        return name
    return name[-limit:]


def _request_path(url: str) -> str:
    parts = urlsplit(url)
    path = parts.path or "/"
    if parts.query:
        path = "{}?{}".format(path, parts.query)
    return path


def _wrap_tls(raw, hostname):
    context = ssl.create_default_context()
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    # An IP literal is the name to verify: the certificate must list it in a
    # subjectAltName. Hostname checking stays on for both names and addresses.
    return context.wrap_socket(raw, server_hostname=hostname)


class _PinnedResponse:
    """A response body read from a socket already connected to a checked address."""

    def __init__(self, conn, response):
        self._conn = conn
        self._response = response
        self.status_code = response.status
        self.headers = response.headers

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.close()
        return False

    def close(self):
        self._conn.close()

    def raise_for_status(self):
        if self.status_code >= 400:
            raise OSError("Download failed with status {}".format(self.status_code))

    def iter_content(self, chunk_size=8192):
        while True:
            chunk = self._response.read(chunk_size)
            if not chunk:
                break
            yield chunk


def pinned_get(url, headers=None, resolve=None, timeout=120, connect=None, wrap=None):
    """GET ``url`` over TLS, connected to the address this call just validated.

    ``wrap`` receives ``(socket, hostname)`` and must set the TLS server name
    to that hostname so the certificate is checked against the URL, not the IP.
    """
    ip, hostname, port = _https_endpoint(url, resolve=resolve)
    connector = connect or socket.create_connection
    raw = connector((ip, port), timeout)
    try:
        tls = (wrap or _wrap_tls)(raw, hostname)
    except Exception:
        raw.close()
        raise
    conn = http.client.HTTPSConnection(hostname, port, timeout=timeout)
    conn.sock = tls
    outgoing = dict(headers or {})
    outgoing["Host"] = hostname
    try:
        conn.request("GET", _request_path(url), headers=outgoing)
        response = conn.getresponse()
    except Exception:
        conn.close()
        raise
    return _PinnedResponse(conn, response)


def validated_zip_key(key: str, resolve=None) -> str:
    """Return key when it is a dataset object key or a public https URL.

    Cleartext URLs, other schemes, path traversal, the download cache, and
    hosts that resolve to a non-public address are rejected. HTTPS downloads
    must use :func:`pinned_get` so the connection uses this same address.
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
        _https_endpoint(key, resolve=resolve)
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
