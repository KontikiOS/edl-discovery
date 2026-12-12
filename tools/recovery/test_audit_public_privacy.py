# SPDX-License-Identifier: MIT
# Copyright (c) 2026 KontikiOS contributors

from pathlib import Path
import tempfile
import unittest

from audit_public_privacy import audit_paths, scan_text


class PrivacyAuditTest(unittest.TestCase):
    def test_catches_restricted_extensions_and_unredacted_serial(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "clean.md").write_text('"serial_hex": "REDACTED"\nsha256 Fingerprint=41:1A:B1:10:9B:B5:50:D1:C4:95:BF:15:4B:90:17:08:0B:09:D2:44:8E:25:F2:1A:55:94:1D:3F:00:C4:29:EB\n')
            (root / "leak.json").write_text('{"serial_' + 'hex": "0x1234' + '5678", "mac": "aa:bb:' + 'cc:dd:ee:ff"}\n')
            (root / "dump.bin").write_bytes(b"\x00\x01\x02")
            findings = audit_paths(root, ["clean.md", "leak.json", "dump.bin"])
            rules = {(f["path"], f["rule"]) for f in findings}
            self.assertEqual(
                rules,
                {
                    ("leak.json", "unredacted_serial_json"),
                    ("leak.json", "mac_address_colon"),
                    ("dump.bin", "restricted_extension"),
                },
            )

    def test_scan_text_clean(self):
        self.assertEqual(scan_text("HWID=0x000cc0e100000000\n", "doc.md"), [])


if __name__ == "__main__":
    unittest.main()
