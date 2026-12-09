"""Allow-list for SQL executed with the datapusher sysadmin token."""

import re

_RESOURCE_ID = re.compile(r"^[A-Za-z0-9_-]{1,128}$")


class UnsafeDownloadSql(ValueError):
    """The download query is not the SELECT for the requested resource."""


def validated_download_sql(sql: str, resource_id: str) -> str:
    """Return sql when it is exactly ``SELECT * FROM "<resource_id>"``.

    The resource id is restricted to an unquoted identifier. Extra statements,
    comments, UNION, and LIMIT clauses are rejected. The worker adds its own
    LIMIT/OFFSET after this check.
    """
    if (
        not isinstance(sql, str)
        or not isinstance(resource_id, str)
        or "\x00" in sql
        or _RESOURCE_ID.fullmatch(resource_id) is None
    ):
        raise UnsafeDownloadSql("Rejected download query")
    normalized = " ".join(sql.split())
    expected = 'SELECT * FROM "{}"'.format(resource_id)
    if normalized != expected:
        raise UnsafeDownloadSql("Rejected download query")
    return normalized
