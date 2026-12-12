# SPDX-License-Identifier: MIT
# Copyright (c) 2026 KontikiOS contributors

import hashlib
import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest import mock
import zlib

from edl_backup import check_free_space, parse_gpt_entries, select_targets, verify_manifest
from verify_backup import PARTITIONS


def _build_synthetic_gpt(sectors: int = 61071360):
    entries = bytearray(48 * 128)
    for i, (name, (start, count)) in enumerate(PARTITIONS.items()):
        struct.pack_into("<16s16s3Q72s", entries, 128 * i, b"type", bytes([i + 1]),
                         start, start + count - 1, 0, name.encode("utf-16-le"))

    def header(here, peer, table):
        hdr = bytearray(512)
        struct.pack_into("<8s4I4Q16sQ3I", hdr, 0, b"EFI PART", 0x10000, 92, 0, 0,
                         here, peer, 34, sectors - 34, b"disk", table, 48, 128,
                         zlib.crc32(entries))
        struct.pack_into("<I", hdr, 16, zlib.crc32(hdr[:92]))
        return hdr

    pmbr = bytearray(512)
    pmbr[450] = 0xEE
    struct.pack_into("<II", pmbr, 454, 1, 0xFFFFFFFF)
    pmbr[510:] = b"\x55\xaa"
    # Pad primary to 34 sectors, backup to 33 sectors
    primary = bytes(pmbr + header(1, sectors - 1, 2) + entries).ljust(34 * 512, b"\x00")
    backup = bytes(entries).ljust(32 * 512, b"\x00") + bytes(header(sectors - 1, 1, sectors - 33))
    return primary, backup


class EdlBackupTest(unittest.TestCase):
    def test_parse_select_and_verify_manifest(self):
        primary, backup = _build_synthetic_gpt()
        total, parts = parse_gpt_entries(primary)
        self.assertEqual(total, 61071360)
        self.assertEqual(len(parts), 3)

        small = select_targets("small-safe", total, parts)
        self.assertEqual([t["name"] for t in small], ["gpt_main0", "gpt_backup0", "boot", "recovery", "vbmeta"])

        full = select_targets("full-user-area", total, parts)
        self.assertEqual(full[-1]["bytes"], 61071360 * 512)

        with tempfile.TemporaryDirectory() as d:
            bdir = Path(d)
            (bdir / "gpt_main0.bin").write_bytes(primary)
            (bdir / "gpt_backup0.bin").write_bytes(backup)
            (bdir / "boot.img").write_bytes(b"BOOTDATA")
            entries = []
            for fname, start, count in (("gpt_main0.bin", 0, 34), ("gpt_backup0.bin", total - 33, 33), ("boot.img", 262144, 1)):
                raw = (bdir / fname).read_bytes()
                entries.append({
                    "name": fname.split(".")[0],
                    "file": fname,
                    "lun": 0,
                    "start_sector": start,
                    "num_sectors": count,
                    "bytes": len(raw),
                    "sha256": hashlib.sha256(raw).hexdigest(),
                })
            (bdir / "manifest.json").write_text(json.dumps({
                "schema": "konos-edl-backup-v1",
                "total_sectors": total,
                "entries": entries,
            }))
            res = verify_manifest(bdir)
            self.assertEqual(res["verified_files"], 3)
            self.assertEqual(res["gpt_partitions"], 3)

            # Corrupt one byte and verify failure
            (bdir / "boot.img").write_bytes(b"BOOTDATX")
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                verify_manifest(bdir)

    def test_free_space_check_rejects_huge_requirement(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaisesRegex(OSError, "Insufficient free space"):
                check_free_space(Path(d), 10**16, margin_bytes=0)

    def test_verify_full_user_area_and_reference_match(self):
        total = 100
        entries = bytearray(48 * 128)
        struct.pack_into("<16s16s3Q72s", entries, 0, b"type", b"\x01" + bytes(15), 34, 35, 0, "boot".encode("utf-16-le"))
        struct.pack_into("<16s16s3Q72s", entries, 128, b"type", b"\x02" + bytes(15), 36, 37, 0, "recovery".encode("utf-16-le"))
        struct.pack_into("<16s16s3Q72s", entries, 256, b"type", b"\x03" + bytes(15), 38, 38, 0, "vbmeta".encode("utf-16-le"))

        def hdr(here, peer, tbl):
            h = bytearray(512)
            struct.pack_into("<8s4I4Q16sQ3I", h, 0, b"EFI PART", 0x10000, 92, 0, 0,
                             here, peer, 34, total - 34, b"disk", tbl, 48, 128, zlib.crc32(entries))
            struct.pack_into("<I", h, 16, zlib.crc32(h[:92]))
            return h

        pmbr = bytearray(512)
        pmbr[450] = 0xEE
        struct.pack_into("<II", pmbr, 454, 1, 0xFFFFFFFF)
        pmbr[510:] = b"\x55\xaa"
        primary = bytes(pmbr + hdr(1, total - 1, 2) + entries).ljust(34 * 512, b"\x00")
        backup = bytes(entries).ljust(32 * 512, b"\x00") + bytes(hdr(total - 1, 1, total - 33))
        raw = bytearray(primary + b"\x00" * ((total - 67) * 512) + backup)
        boot_bytes = b"BOOT" * 256
        rec_bytes = b"RECV" * 256
        raw[34 * 512 : 36 * 512] = boot_bytes
        raw[36 * 512 : 38 * 512] = rec_bytes

        with tempfile.TemporaryDirectory() as d:
            bdir = Path(d) / "full"
            rdir = Path(d) / "ref"
            bdir.mkdir()
            rdir.mkdir()
            (bdir / "gpt_main0.bin").write_bytes(primary)
            (bdir / "gpt_backup0.bin").write_bytes(backup)
            (bdir / "mmcblk0_user_area.raw").write_bytes(raw)
            (rdir / "boot.img").write_bytes(boot_bytes)
            (rdir / "recovery.img").write_bytes(rec_bytes)
            (rdir / "vbmeta.img").write_bytes(bytes(512))
            m_entries = []
            for name, fname, start, count in (
                ("gpt_main0", "gpt_main0.bin", 0, 34),
                ("gpt_backup0", "gpt_backup0.bin", total - 33, 33),
                ("mmcblk0_user_area", "mmcblk0_user_area.raw", 0, total),
            ):
                data = (bdir / fname).read_bytes()
                m_entries.append({
                    "name": name, "file": fname, "lun": 0, "start_sector": start,
                    "num_sectors": count, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(),
                })
            (bdir / "manifest.json").write_text(json.dumps({
                "schema": "konos-edl-backup-v1", "total_sectors": total, "sector_size": 512, "entries": m_entries,
            }))
            with mock.patch.dict(PARTITIONS, {"boot": (34, 2), "recovery": (36, 2), "vbmeta": (38, 1)}, clear=True):
                res = verify_manifest(bdir, reference_dir=rdir)
            self.assertEqual(res["full_dump_checks"]["gpt_partitions_in_raw"], 3)
            self.assertEqual(res["full_dump_checks"]["matched_reference_partitions"], ["boot", "recovery", "vbmeta"])


if __name__ == "__main__":
    unittest.main()
