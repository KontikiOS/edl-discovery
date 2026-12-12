# SPDX-License-Identifier: MIT
# Copyright (c) 2026 KontikiOS contributors

import hashlib
import io
from pathlib import Path
import tempfile
import unittest

from fetch_artifacts import ArtifactSpec, fetch_artifact, verify_artifact_file


class FetchArtifactsTest(unittest.TestCase):
    def test_fetch_and_verify_roundtrip(self):
        payload = b"hello qualcomm"
        spec = ArtifactSpec(
            key="test",
            filename="sample.bin",
            url="https://example.invalid/sample.bin",
            version="1",
            expected_bytes=len(payload),
            expected_sha256=hashlib.sha256(payload).hexdigest(),
            expected_md5=hashlib.md5(payload).hexdigest(),
            classification="PUBLIC",
            license_status="Test",
            notes="Test",
        )

        def fake_open(req, timeout=60):
            return io.BytesIO(payload)

        with tempfile.TemporaryDirectory() as d:
            out = Path(d)
            r1 = fetch_artifact(spec, out, opener=fake_open)
            self.assertEqual(r1["status"], "verified")
            r2 = fetch_artifact(spec, out, opener=lambda *a, **kw: (_ for _ in ()).throw(AssertionError("should use cache")))
            self.assertEqual(r2["status"], "cached_verified")

    def test_rejects_corrupt_download(self):
        payload = b"expected"
        spec = ArtifactSpec(
            key="test",
            filename="bad.bin",
            url="https://example.invalid/bad.bin",
            version="1",
            expected_bytes=len(payload),
            expected_sha256=hashlib.sha256(payload).hexdigest(),
            expected_md5=None,
            classification="PUBLIC",
            license_status="Test",
            notes="Test",
        )
        with tempfile.TemporaryDirectory() as d:
            out = Path(d)
            with self.assertRaisesRegex(ValueError, "size|SHA-256"):
                fetch_artifact(spec, out, opener=lambda req, timeout=60: io.BytesIO(b"corrupt!"))
            self.assertFalse((out / "bad.bin").exists())
            self.assertFalse((out / "bad.bin.part").exists())


if __name__ == "__main__":
    unittest.main()
