"""Allow-list for SQL executed with the datapusher sysadmin token."""

import re

_TABLE_NAME = re.compile(r"^[A-Za-z0-9_-]{1,128}$")
_CARTO_ACCOUNT = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?$")


class UnsafeDownloadSql(ValueError):
    """The download query is not the SELECT for the authorized table."""


def validated_download_sql(sql: str, table_name: str) -> str:
    """Return sql when it is exactly ``SELECT * FROM "<table_name>"``.

    ``table_name`` is the datastore resource id or the Resource Watch table
    name chosen by prefect_download_from_store. Extra statements, comments,
    UNION, and LIMIT clauses are rejected. The worker adds its own
    LIMIT/OFFSET after this check.
    """
    if (
        not isinstance(sql, str)
        or not isinstance(table_name, str)
        or "\x00" in sql
        or _TABLE_NAME.fullmatch(table_name) is None
    ):
        raise UnsafeDownloadSql("Rejected download query")
    normalized = " ".join(sql.split())
    expected = 'SELECT * FROM "{}"'.format(table_name)
    if normalized != expected:
        raise UnsafeDownloadSql("Rejected download query")
    return normalized


def validated_carto_account(account: str) -> str:
    """A single DNS label. The worker only queries ``<account>.carto.com``."""
    if not isinstance(account, str) or _CARTO_ACCOUNT.fullmatch(account) is None:
        raise UnsafeDownloadSql("Rejected download query")
    return account
