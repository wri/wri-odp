import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tasks.zip_guard import UnsafeZipKey, validated_zip_key


STORED_KEY = "org/ckan/resources/550e8400-e29b-41d4-a716-446655440000/forest.csv"


def _public(host):
    return ["1.1.1.1"]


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


if __name__ == "__main__":
    unittest.main()
