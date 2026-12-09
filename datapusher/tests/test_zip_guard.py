import ssl
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tasks.zip_guard import (
    UnsafeZipKey,
    _wrap_tls,
    archive_entry_label,
    pinned_get,
    validated_zip_key,
)


STORED_KEY = "org/ckan/resources/550e8400-e29b-41d4-a716-446655440000/forest.csv"


def _public(host):
    return ["1.1.1.1"]


class ArchiveEntryLabelTests(unittest.TestCase):
    def test_keeps_the_extension_of_a_long_name(self):
        long_csv = ("a" * 80) + ".csv"
        self.assertTrue(archive_entry_label(long_csv).endswith(".csv"))
        self.assertEqual(len(archive_entry_label(long_csv)), 40)

    def test_keeps_a_short_name(self):
        self.assertEqual(archive_entry_label("forest.csv"), "forest.csv")
        self.assertEqual(archive_entry_label("geotiff"), "geotiff")


class ZipKeyGuardTests(unittest.TestCase):
    def test_accepts_a_stored_object_key(self):
        self.assertEqual(validated_zip_key(STORED_KEY), STORED_KEY)

    def test_accepts_a_public_https_url(self):
        url = "https://data-api.globalforestwatch.org/dataset/gfw/latest/download/geotiff"
        self.assertEqual(validated_zip_key(url, resolve=_public), url)

    def test_rejects_internal_and_arbitrary_targets(self):
        payloads = [
            "http://169.254.169.254/latest/meta-data",
            "https://169.254.169.254/latest/meta-data",
            "http://localhost/secret",
            "https://minio/secret",
            "https://metadata.google.internal/",
            "../secrets",
            "/etc/passwd",
            "_downloads_cache/secret.zip",
            "org/../../secrets",
            "https://evil.example/file\n",
            "",
            None,
        ]
        for payload in payloads:
            with self.subTest(payload=payload):
                with self.assertRaises(UnsafeZipKey):
                    validated_zip_key(payload, resolve=_public)

    def test_rejects_a_hostname_that_resolves_to_a_private_address(self):
        url = "https://internal.example/secret"
        with self.assertRaises(UnsafeZipKey):
            validated_zip_key(url, resolve=lambda host: ["10.0.0.5"])

    def test_connects_to_the_validated_address(self):
        seen = {}

        def connect(address, timeout):
            seen["address"] = address
            raise ConnectionError("stop")

        url = "https://data-api.globalforestwatch.org/dataset/gfw/latest/download/geotiff?tile_id=30N_000E"
        with self.assertRaises(ConnectionError):
            pinned_get(url, resolve=_public, connect=connect)
        self.assertEqual(seen["address"], ("1.1.1.1", 443))

    def test_tls_uses_the_url_hostname(self):
        seen = {}

        class _Socket:
            def close(self):
                seen["closed"] = True

        def connect(address, timeout):
            return _Socket()

        def wrap(raw, hostname):
            seen["hostname"] = hostname
            raise ConnectionError("stop")

        url = "https://cdn.example.com/forest.csv"
        with self.assertRaises(ConnectionError):
            pinned_get(url, resolve=_public, connect=connect, wrap=wrap)
        self.assertEqual(seen["hostname"], "cdn.example.com")
        self.assertTrue(seen["closed"])

    def test_tls_requires_version_1_2(self):
        seen = []
        real_create = ssl.create_default_context

        def create_default_context():
            context = real_create()

            def wrap_socket(raw, server_hostname=None):
                seen.append(
                    {
                        "minimum": context.minimum_version,
                        "hostname": server_hostname,
                        "check_hostname": context.check_hostname,
                    }
                )
                raise ConnectionError("stop")

            context.wrap_socket = wrap_socket
            return context

        original = ssl.create_default_context
        ssl.create_default_context = create_default_context
        try:
            with self.assertRaises(ConnectionError):
                _wrap_tls(object(), "cdn.example.com")
            with self.assertRaises(ConnectionError):
                _wrap_tls(object(), "1.1.1.1")
        finally:
            ssl.create_default_context = original

        self.assertEqual(
            seen,
            [
                {
                    "minimum": ssl.TLSVersion.TLSv1_2,
                    "hostname": "cdn.example.com",
                    "check_hostname": True,
                },
                {
                    "minimum": ssl.TLSVersion.TLSv1_2,
                    "hostname": "1.1.1.1",
                    "check_hostname": True,
                },
            ],
        )

    def test_private_resolution_never_connects(self):
        def connect(address, timeout):
            raise AssertionError("connected to {}".format(address))

        with self.assertRaises(UnsafeZipKey):
            pinned_get(
                "https://internal.example/secret",
                resolve=lambda host: ["10.0.0.5"],
                connect=connect,
            )


if __name__ == "__main__":
    unittest.main()
