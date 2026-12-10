import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tasks.sql_guard import (
    UnsafeDownloadSql,
    validated_carto_account,
    validated_download_sql,
)


RESOURCE_ID = "550e8400-e29b-41d4-a716-446655440000"
SAFE_SQL = 'SELECT * FROM "{}"'.format(RESOURCE_ID)


class DownloadSqlGuardTests(unittest.TestCase):
    def test_accepts_select_for_the_requested_resource(self):
        self.assertEqual(validated_download_sql(SAFE_SQL, RESOURCE_ID), SAFE_SQL)

    def test_accepts_extra_whitespace(self):
        self.assertEqual(
            validated_download_sql(
                '  SELECT   *\nFROM   "{}"  '.format(RESOURCE_ID), RESOURCE_ID
            ),
            SAFE_SQL,
        )

    def test_rejects_a_different_table(self):
        with self.assertRaises(UnsafeDownloadSql):
            validated_download_sql('SELECT * FROM "user"', RESOURCE_ID)

    def test_accepts_resource_watch_table_name(self):
        sql = 'SELECT * FROM "forest_cover"'
        self.assertEqual(validated_download_sql(sql, "forest_cover"), sql)

    def test_rejects_ckan_id_when_the_authorized_table_differs(self):
        with self.assertRaises(UnsafeDownloadSql):
            validated_download_sql(SAFE_SQL, "forest_cover")

    def test_carto_account_is_a_single_label(self):
        self.assertEqual(validated_carto_account("wri-rw"), "wri-rw")
        for account in ["", "evil.example", "wri-rw.carto.com", "a/b", None]:
            with self.subTest(account=account):
                with self.assertRaises(UnsafeDownloadSql):
                    validated_carto_account(account)

    def test_rejects_injected_statements(self):
        payloads = [
            'SELECT * FROM "{}" ; SELECT pg_sleep(5)'.format(RESOURCE_ID),
            'SELECT * FROM "{}"; DROP TABLE foo'.format(RESOURCE_ID),
            'SELECT * FROM "{}" UNION SELECT * FROM "user"'.format(RESOURCE_ID),
            'SELECT * FROM "{}" limit 1; SELECT * FROM "user"'.format(RESOURCE_ID),
            'SELECT * FROM "{}" LIMIT 1'.format(RESOURCE_ID),
            'SELECT * FROM "{}" --'.format(RESOURCE_ID),
            'SELECT * FROM "{}" /*x*/'.format(RESOURCE_ID),
            'SELECT * FROM "{}" WHERE 1=1'.format(RESOURCE_ID),
            "SELECT pg_read_file('/etc/passwd')",
            "'; SELECT 1 --",
            'SELECT * FROM "{}";'.format(RESOURCE_ID),
            "",
            None,
        ]
        for payload in payloads:
            with self.subTest(payload=payload):
                with self.assertRaises(UnsafeDownloadSql):
                    validated_download_sql(payload, RESOURCE_ID)

    def test_rejects_unsafe_resource_ids(self):
        for resource_id in ["", 'id"', "id;drop", "id with spaces", None]:
            with self.subTest(resource_id=resource_id):
                with self.assertRaises(UnsafeDownloadSql):
                    validated_download_sql(
                        'SELECT * FROM "{}"'.format(resource_id), resource_id
                    )


if __name__ == "__main__":
    unittest.main()
