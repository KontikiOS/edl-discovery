# SPDX-License-Identifier: MIT
# Copyright (c) 2026 KontikiOS contributors

import hashlib
from pathlib import Path
import struct
import tempfile
import unittest
import zlib

from verify_backup import PARTITIONS, verify_gpt, verify_pair


class BackupTest(unittest.TestCase):
    def test_gpt(self):
        sectors = 61071360
        entries = bytearray(128 * 128)
        for i, (name, (start, count)) in enumerate(PARTITIONS.items()):
            struct.pack_into("<16s16s3Q72s", entries, 128 * i, b"type", bytes([i + 1]),
                             start, start + count - 1, 0, name.encode("utf-16-le"))

        def header(here, peer, table):
            hdr = bytearray(512)
            struct.pack_into("<8s4I4Q16sQ3I", hdr, 0, b"EFI PART", 0x10000, 92, 0, 0,
                             here, peer, 34, sectors - 34, b"disk", table, 128, 128,
                             zlib.crc32(entries))
            struct.pack_into("<I", hdr, 16, zlib.crc32(hdr[:92]))
            return hdr

        pmbr = bytearray(512)
        pmbr[450] = 0xEE
        struct.pack_into("<II", pmbr, 454, 1, sectors - 1)
        pmbr[510:] = b"\x55\xaa"
        with tempfile.TemporaryDirectory() as folder:
            primary, backup = Path(folder) / "primary", Path(folder) / "backup"
            primary.write_bytes(pmbr + header(1, sectors - 1, 2) + entries)
            backup_header = header(sectors - 1, 1, sectors - 33)
            backup.write_bytes(entries + backup_header)
            self.assertEqual(verify_gpt(primary, backup, sectors), 3)
            # Qualcomm factory PMBR uses 0xFFFFFFFF as SizeInLBA even on 32 GiB eMMC.
            pmbr_qcom = bytearray(pmbr)
            struct.pack_into("<I", pmbr_qcom, 458, 0xFFFFFFFF)
            primary.write_bytes(pmbr_qcom + header(1, sectors - 1, 2) + entries)
            self.assertEqual(verify_gpt(primary, backup, sectors), 3)
            primary.write_bytes(pmbr + header(1, sectors - 1, 2) + entries)
            entries[0] ^= 1
            backup.write_bytes(entries + header(sectors - 1, 1, sectors - 33))
            with self.assertRaisesRegex(ValueError, "disagree"):
                verify_gpt(primary, backup, sectors)
            backup.write_bytes(entries + backup_header)
            with self.assertRaisesRegex(ValueError, "array CRC"):
                verify_gpt(primary, backup, sectors)
            entries[0] ^= 1
            for label, guid in (("duplicate", entries[16:32]), ("zero", bytes(16))):
                with self.subTest(guid=label):
                    entries[128 + 16:128 + 32] = guid
                    primary.write_bytes(pmbr + header(1, sectors - 1, 2) + entries)
                    backup.write_bytes(entries + header(sectors - 1, 1, sectors - 33))
                    with self.assertRaisesRegex(ValueError, "partition GUID"):
                        verify_gpt(primary, backup, sectors)

    def test_repeat(self):
        with tempfile.TemporaryDirectory() as folder:
            first, second = Path(folder) / "a", Path(folder) / "b"
            first.write_bytes(b"abc")
            second.write_bytes(b"abc")
            self.assertEqual(verify_pair(first, second, 3), hashlib.sha256(b"abc").hexdigest())
            with self.assertRaisesRegex(ValueError, "aliases"):
                verify_pair(first, first, 3)
            second.write_bytes(b"xyz")
            with self.assertRaisesRegex(ValueError, "differ"):
                verify_pair(first, second, 3)
            with self.assertRaisesRegex(ValueError, "length"):
                verify_pair(first, second, 4)

    def test_blank_repeat_is_not_a_usable_backup(self):
        with tempfile.TemporaryDirectory() as folder:
            first, second = Path(folder) / "a", Path(folder) / "b"
            for byte in (b"\x00", b"\xff"):
                with self.subTest(byte=byte):
                    first.write_bytes(byte * 128)
                    second.write_bytes(byte * 128)
                    with self.assertRaisesRegex(ValueError, "contains only"):
                        verify_pair(first, second, 128)
