# SPDX-License-Identifier: MIT
# Copyright (c) 2026 KontikiOS contributors

import hashlib
import json
from pathlib import Path
import re
import struct
import tempfile
import unittest
import zlib

from firehose_ro import FirehoseConfig, FirehoseError, SECTOR_SIZE
from firehose_wr_test import (
    ALLOWED_COUNT,
    ALLOWED_PART_BYTES,
    ALLOWED_PART_FIRST_LBA,
    ALLOWED_PART_LAST_LBA,
    ALLOWED_START_MIN,
    BoundedFirehoseWriter,
    EXPECTED_BLOCK_SIZE,
    EXPECTED_PROD_NAME,
    EXPECTED_TOTAL_BLOCKS,
    build_test_pattern,
    describe_lba_geometry,
    parse_confirm_range,
    run_preflight,
    run_restore_only,
    run_verify_and_restore,
    run_verify_post_restore,
    run_write_test,
    validate_write_bounds,
)
from sahara_id import SaharaError


def _make_valid_gpt_pair(
    total_blocks: int = EXPECTED_TOTAL_BLOCKS,
    rawdump_first: int = ALLOWED_PART_FIRST_LBA,
    rawdump_last: int = ALLOWED_PART_LAST_LBA,
) -> tuple[bytes, bytes]:
    primary = bytearray(34 * SECTOR_SIZE)
    backup = bytearray(33 * SECTOR_SIZE)

    # Protective MBR at LBA 0
    primary[450] = 0xEE
    struct.pack_into("<II", primary, 454, 1, min(total_blocks - 1, 0xFFFFFFFF))
    primary[510:512] = b"\x55\xAA"

    # GPT Partition Entries (boot, recovery, rawdump, vbmeta required by verify_gpt)
    entries = bytearray(128 * 128)
    specs = [
        ("boot", 262144, 262144 + 131072 - 1),
        ("recovery", 393216, 393216 + 131072 - 1),
        ("rawdump", rawdump_first, rawdump_last),
        ("vbmeta", 10485760, 10485760 + 128 - 1),
    ]
    for idx, (name, fl, ll) in enumerate(specs):
        off = idx * 128
        entries[off : off + 16] = bytes([idx + 1]) * 16
        entries[off + 16 : off + 32] = bytes([0x10 + idx]) * 16
        struct.pack_into("<QQQ", entries, off + 32, fl, ll, 0)
        name_u16 = name.encode("utf-16-le")
        entries[off + 56 : off + 56 + len(name_u16)] = name_u16

    entries_crc = zlib.crc32(entries) & 0xFFFFFFFF
    primary[2 * SECTOR_SIZE : 2 * SECTOR_SIZE + len(entries)] = entries
    backup[0 : len(entries)] = entries

    disk_guid = b"\xAA" * 16
    first_usable = 34
    last_usable = total_blocks - 34

    hdr_p = bytearray(92)
    struct.pack_into(
        "<8sIIIIQQQQ16sQIII",
        hdr_p,
        0,
        b"EFI PART",
        0x00010000,
        92,
        0,
        0,
        1,
        total_blocks - 1,
        first_usable,
        last_usable,
        disk_guid,
        2,
        128,
        128,
        entries_crc,
    )
    struct.pack_into("<I", hdr_p, 16, zlib.crc32(hdr_p) & 0xFFFFFFFF)
    primary[SECTOR_SIZE : SECTOR_SIZE + 92] = hdr_p

    hdr_b = bytearray(92)
    struct.pack_into(
        "<8sIIIIQQQQ16sQIII",
        hdr_b,
        0,
        b"EFI PART",
        0x00010000,
        92,
        0,
        0,
        total_blocks - 1,
        1,
        first_usable,
        last_usable,
        disk_guid,
        total_blocks - 33,
        128,
        128,
        entries_crc,
    )
    struct.pack_into("<I", hdr_b, 16, zlib.crc32(hdr_b) & 0xFFFFFFFF)
    backup[32 * SECTOR_SIZE : 32 * SECTOR_SIZE + 92] = hdr_b
    return bytes(primary), bytes(backup)


class StatefulMockFirehoseTransport:
    """In-memory Firehose target tracking sparse LUN 0 sectors across reconnects."""

    def __init__(
        self,
        *,
        max_payload: int = 2048,
        fail_write_after_chunks: int | None = None,
        short_write: bool = False,
        nak_program: bool = False,
        zlp_error: Exception | None = None,
        total_blocks: int = EXPECTED_TOTAL_BLOCKS,
        prod_name: str = EXPECTED_PROD_NAME,
    ) -> None:
        self.sectors: dict[tuple[int, int], bytes] = {}
        gpt_p, gpt_b = _make_valid_gpt_pair(total_blocks=total_blocks)
        for lba in range(len(gpt_p) // SECTOR_SIZE):
            self.sectors[(0, lba)] = gpt_p[lba * SECTOR_SIZE : (lba + 1) * SECTOR_SIZE]
        backup_base = total_blocks - 33
        for lba in range(len(gpt_b) // SECTOR_SIZE):
            self.sectors[(0, backup_base + lba)] = gpt_b[lba * SECTOR_SIZE : (lba + 1) * SECTOR_SIZE]

        self.max_payload = max_payload
        self.total_blocks = total_blocks
        self.prod_name = prod_name
        self.fail_write_after_chunks = fail_write_after_chunks
        self.short_write = short_write
        self.nak_program = nak_program
        self.zlp_error = zlp_error

        self.tx_log: list[bytes] = []
        self.rx_queue: list[bytes] = []
        self._program_state: dict[str, int] | None = None
        self._program_buf = bytearray()
        self._write_chunks_seen = 0
        self._expect_zlp = False
        self.stray_corrupt_lba: int | None = None

    def clone_after_reboot(self) -> "StatefulMockFirehoseTransport":
        fresh = StatefulMockFirehoseTransport(
            max_payload=self.max_payload,
            total_blocks=self.total_blocks,
            prod_name=self.prod_name,
        )
        fresh.sectors = dict(self.sectors)
        return fresh

    def read_sector(self, lun: int, lba: int) -> bytes:
        return self.sectors.get((lun, lba), b"\x00" * SECTOR_SIZE)

    def read(self, size: int = 4096, timeout_ms: int = 2000) -> bytes:
        if not self.rx_queue:
            return b""
        pkt = self.rx_queue.pop(0)
        if len(pkt) > size:
            self.rx_queue.insert(0, pkt[size:])
            return pkt[:size]
        return pkt

    def write(self, data: bytes, timeout_ms: int = 2000) -> int:
        self.tx_log.append(data)
        if data == b"" and self._expect_zlp:
            self._expect_zlp = False
            if self.zlp_error is not None:
                raise self.zlp_error
            return 0
        self._expect_zlp = False
        if self._program_state is not None:
            self._write_chunks_seen += 1
            if self.fail_write_after_chunks is not None and self._write_chunks_seen >= self.fail_write_after_chunks:
                raise SaharaError("USB write error: simulated disconnect")
            if self.short_write:
                return len(data) // 2
            self._program_buf.extend(data)
            self._expect_zlp = True
            expected = self._program_state["count"] * SECTOR_SIZE
            if len(self._program_buf) == expected:
                lun = self._program_state["lun"]
                start = self._program_state["start"]
                for i in range(self._program_state["count"]):
                    self.sectors[(lun, start + i)] = bytes(self._program_buf[i * SECTOR_SIZE : (i + 1) * SECTOR_SIZE])
                if self.stray_corrupt_lba is not None:
                    self.sectors[(lun, self.stray_corrupt_lba)] = b"\xDE" + (b"\x00" * (SECTOR_SIZE - 1))
                self._program_state = None
                self._program_buf.clear()
                self.rx_queue.append(
                    b'<?xml version="1.0" encoding="UTF-8" ?><data><response value="ACK" rawmode="false" /></data>'
                )
            elif len(self._program_buf) > expected:
                raise AssertionError("Received more payload bytes than expected")
            return len(data)

        text = data.decode("utf-8", errors="replace")
        if "<nop" in text:
            self.rx_queue.append(b'<?xml version="1.0" encoding="UTF-8" ?><data><response value="ACK" /></data>')
        elif "<configure" in text:
            self.rx_queue.append(
                f'<?xml version="1.0" encoding="UTF-8" ?><data><response value="ACK" '
                f'TargetName="8996" MemoryName="eMMC" Version="1" '
                f'MaxPayloadSizeToTargetInBytes="{self.max_payload}" '
                f'MaxPayloadSizeFromTargetInBytes="4096" MaxXMLSizeInBytes="4096" ZlpAwareHost="1" /></data>'.encode()
            )
        elif "<getstorageinfo" in text:
            info_json = json.dumps(
                {
                    "storage_info": {
                        "total_blocks": self.total_blocks,
                        "block_size": EXPECTED_BLOCK_SIZE,
                        "page_size": 512,
                        "num_physical": 3,
                        "manufacturer_id": 21,
                        "serial_num": 999999,
                        "fw_version": "0x1",
                        "mem_type": "eMMC",
                        "prod_name": self.prod_name,
                    }
                }
            )
            self.rx_queue.append(f'<?xml version="1.0" encoding="UTF-8" ?><data><log value="INFO: {info_json.replace(chr(34), "&quot;")}"/></data>'.encode())
            self.rx_queue.append(b'<?xml version="1.0" encoding="UTF-8" ?><data><response value="ACK" /></data>')
        elif "<read " in text:
            lun = int(re.search(r'physical_partition_number="(\d+)"', text).group(1))
            start = int(re.search(r'start_sector="(\d+)"', text).group(1))
            count = int(re.search(r'num_partition_sectors="(\d+)"', text).group(1))
            self.rx_queue.append(
                b'<?xml version="1.0" encoding="UTF-8" ?><data><response value="ACK" rawmode="true" /></data>'
            )
            raw = b"".join(self.read_sector(lun, start + i) for i in range(count))
            self.rx_queue.append(raw)
            self.rx_queue.append(
                b'<?xml version="1.0" encoding="UTF-8" ?><data><response value="ACK" rawmode="false" /></data>'
            )
        elif "<program " in text:
            if self.nak_program:
                self.rx_queue.append(
                    b'<?xml version="1.0" encoding="UTF-8" ?><data><response value="NAK" rawmode="false" /></data>'
                )
            else:
                lun = int(re.search(r'physical_partition_number="(\d+)"', text).group(1))
                start = int(re.search(r'start_sector="(\d+)"', text).group(1))
                count = int(re.search(r'num_partition_sectors="(\d+)"', text).group(1))
                self._program_state = {"lun": lun, "start": start, "count": count}
                self._program_buf.clear()
                self.rx_queue.append(
                    b'<?xml version="1.0" encoding="UTF-8" ?><data><response value="ACK" rawmode="true" /></data>'
                )
        elif "<power " in text:
            self.rx_queue.append(b'<?xml version="1.0" encoding="UTF-8" ?><data><response value="ACK" /></data>')
        else:
            raise AssertionError(f"Unexpected XML sent by writer: {text}")
        return len(data)

    def close(self) -> None:
        pass


class FirehoseWriteTestSuite(unittest.TestCase):
    def _init_writer(self, tr: StatefulMockFirehoseTransport) -> tuple[BoundedFirehoseWriter, FirehoseConfig]:
        fh = BoundedFirehoseWriter(tr)
        fh.nop()
        cfg = fh.configure("eMMC")
        return fh, cfg

    def test_exact_lba_and_byte_offset_arithmetic(self):
        geom = describe_lba_geometry()
        self.assertEqual(geom["sector_size"], 512)
        self.assertEqual(geom["rawdump"]["byte_start"], 5234491392)
        self.assertEqual(geom["rawdump"]["byte_start_hex"], "0x138000000")
        self.assertEqual(geom["rawdump"]["byte_end_exclusive"], 5368709120)
        self.assertEqual(geom["rawdump"]["byte_end_exclusive_hex"], "0x140000000")
        self.assertEqual(geom["rawdump"]["bytes"], ALLOWED_PART_BYTES)
        self.assertEqual(geom["target"]["byte_start"], 5301600256)
        self.assertEqual(geom["target"]["byte_start_hex"], "0x13c000000")
        self.assertEqual(geom["target"]["byte_end_exclusive"], 5301604352)
        self.assertEqual(geom["target"]["byte_end_exclusive_hex"], "0x13c001000")
        self.assertEqual(geom["target"]["bytes"], 4096)
        self.assertEqual(geom["left_margin_sectors"], 131072)
        self.assertEqual(geom["right_margin_sectors"], 131064)

    def test_bounds_and_confirm_range_refusals(self):
        self.assertEqual(parse_confirm_range(f"0:{ALLOWED_START_MIN}:{ALLOWED_COUNT}"), (0, ALLOWED_START_MIN, ALLOWED_COUNT))
        with self.assertRaisesRegex(FirehoseError, "RPMB"):
            validate_write_bounds(3, ALLOWED_START_MIN, ALLOWED_COUNT)
        for bad_lun in (1, 2, -1):
            with self.assertRaisesRegex(FirehoseError, "LUN"):
                validate_write_bounds(bad_lun, ALLOWED_START_MIN, ALLOWED_COUNT)
        for bad_start, bad_count in [
            (0, 1),
            (ALLOWED_START_MIN - 1, 1),
            (ALLOWED_START_MIN, ALLOWED_COUNT + 1),
            (ALLOWED_START_MIN + 1, ALLOWED_COUNT),
            (ALLOWED_PART_LAST_LBA + 1, 1),
            (ALLOWED_START_MIN, 0),
        ]:
            with self.assertRaises(FirehoseError):
                validate_write_bounds(0, bad_start, bad_count)
        with self.assertRaisesRegex(FirehoseError, "approved range"):
            parse_confirm_range(f"0:{ALLOWED_START_MIN}:4")

    def test_program_sectors_rejects_unaligned_and_bad_args(self):
        tr = StatefulMockFirehoseTransport()
        fh, cfg = self._init_writer(tr)
        with self.assertRaisesRegex(FirehoseError, "multiple"):
            fh.program_sectors(cfg, 0, ALLOWED_START_MIN, b"A" * 513)
        with self.assertRaisesRegex(FirehoseError, "sector_size"):
            fh.program_sectors(cfg, 0, ALLOWED_START_MIN, b"A" * 4096, sector_size=4096)

    def test_full_cycle_backup_write_reconnect_restore_verify(self):
        tr1 = StatefulMockFirehoseTransport(max_payload=2048)
        tr1.sectors[(0, ALLOWED_START_MIN - 1)] = b"\xAA" * SECTOR_SIZE
        tr1.sectors[(0, ALLOWED_START_MIN + ALLOWED_COUNT)] = b"\x55" * SECTOR_SIZE
        fh1, cfg1 = self._init_writer(tr1)

        with tempfile.TemporaryDirectory() as d:
            work_dir = Path(d) / "run1"
            pre = run_preflight(fh1, 0, ALLOWED_START_MIN, ALLOWED_COUNT, 8)
            self.assertTrue(pre["target_all_zero"])
            self.assertFalse(pre["left_guard_all_zero"])
            self.assertFalse(pre["right_guard_all_zero"])
            self.assertIsNotNone(pre["rawdump_full_sha256"])

            wr = run_write_test(fh1, cfg1, work_dir, 0, ALLOWED_START_MIN, ALLOWED_COUNT, 8)
            self.assertEqual(wr["stage"], "immediate_readback_verified")
            self.assertEqual(wr["program_result"]["chunks"], 2)
            self.assertTrue(wr["rawdump_only_permitted_4096_changed"])
            self.assertNotEqual(wr["rawdump_post_write_sha256"], wr["rawdump_pre_sha256"])

            all_tx = b"\n".join(x for x in tr1.tx_log if x.startswith(b"<?xml"))
            for forbidden in (b"<erase", b"<patch", b"sanitize", b"setbootablestoragedrive", b"firmwarewrite"):
                self.assertNotIn(forbidden, all_tx)

            pwr = fh1.power_reset("reset")
            self.assertIn("does not guarantee full eMMC power loss", pwr["warning"])
            tr2 = tr1.clone_after_reboot()
            fh2, cfg2 = self._init_writer(tr2)

            res = run_verify_and_restore(fh2, cfg2, work_dir, 0, ALLOWED_START_MIN, ALLOWED_COUNT)
            self.assertEqual(res["stage"], "restored_and_verified")
            self.assertEqual(res["final_readback_sha256"], res["original_sha256"])
            self.assertEqual(res["rawdump_post_restore_sha256"], res["rawdump_pre_sha256"])
            self.assertTrue(res["rawdump_byte_exact_restored"])
            self.assertEqual(res["gpt_post_restore"]["primary_sha256"], res["gpt_pre"]["primary_sha256"])
            self.assertEqual(res["gpt_post_restore"]["backup_sha256"], res["gpt_pre"]["backup_sha256"])

            # Simulate 2nd EDL restart to prove persistence of the restored original bytes
            fh2.power_reset("reset")
            tr3 = tr2.clone_after_reboot()
            fh3, _ = self._init_writer(tr3)
            res2 = run_verify_post_restore(fh3, work_dir, 0, ALLOWED_START_MIN, ALLOWED_COUNT)
            self.assertEqual(res2["stage"], "post_restore_persistence_verified")
            self.assertEqual(res2["rawdump_post_restore_reconnect_sha256"], res["rawdump_pre_sha256"])
            self.assertTrue(res2["rawdump_post_restore_reconnect_byte_exact"])
            self.assertEqual(res2["gpt_post_restore_reconnect"]["primary_sha256"], res["gpt_pre"]["primary_sha256"])
            self.assertEqual(res2["gpt_post_restore_reconnect"]["backup_sha256"], res["gpt_pre"]["backup_sha256"])

            # Simulate target losing restore after 2nd EDL restart -> caught loudly
            tr3_bad = tr2.clone_after_reboot()
            tr3_bad.sectors[(0, ALLOWED_START_MIN)] = b"\x77" * SECTOR_SIZE
            fh3_bad, _ = self._init_writer(tr3_bad)
            with self.assertRaisesRegex(FirehoseError, "Post-restore persistence mismatch"):
                run_verify_post_restore(fh3_bad, work_dir, 0, ALLOWED_START_MIN, ALLOWED_COUNT)

            for i in range(ALLOWED_COUNT):
                self.assertEqual(tr3.read_sector(0, ALLOWED_START_MIN + i), b"\x00" * SECTOR_SIZE)
            self.assertEqual(tr3.read_sector(0, ALLOWED_START_MIN - 1), b"\xAA" * SECTOR_SIZE)
            self.assertEqual(tr3.read_sector(0, ALLOWED_START_MIN + ALLOWED_COUNT), b"\x55" * SECTOR_SIZE)

            with self.assertRaisesRegex(FirehoseError, "overwrite"):
                run_write_test(fh3, cfg2, work_dir, 0, ALLOWED_START_MIN, ALLOWED_COUNT, 8)

    def test_detects_stray_write_inside_rawdump_and_bad_backup_gpt(self):
        # 1. Stray modification inside rawdump outside the 4096-byte window is caught
        tr = StatefulMockFirehoseTransport()
        tr.stray_corrupt_lba = ALLOWED_PART_LAST_LBA  # far corner of rawdump, outside 8-sector guards!
        fh, cfg = self._init_writer(tr)
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaisesRegex(FirehoseError, "outside permitted window"):
                run_write_test(fh, cfg, Path(d) / "stray", 0, ALLOWED_START_MIN, ALLOWED_COUNT, 8)

        # 2. Corrupted backup GPT CRC is rejected before write
        tr_bad_bak = StatefulMockFirehoseTransport()
        hdr_sec = bytearray(tr_bad_bak.sectors[(0, EXPECTED_TOTAL_BLOCKS - 1)])
        hdr_sec[16] ^= 0xFF
        tr_bad_bak.sectors[(0, EXPECTED_TOTAL_BLOCKS - 1)] = bytes(hdr_sec)
        fh_bb, cfg_bb = self._init_writer(tr_bad_bak)
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaisesRegex(FirehoseError, "Both-GPT verification failed"):
                run_write_test(fh_bb, cfg_bb, Path(d) / "badbak", 0, ALLOWED_START_MIN, ALLOWED_COUNT, 8)

    def test_usb_errors_nak_zlp_and_geometry_guards(self):
        tr_disc = StatefulMockFirehoseTransport(max_payload=2048, fail_write_after_chunks=2)
        fh_disc, cfg_disc = self._init_writer(tr_disc)
        with tempfile.TemporaryDirectory() as d:
            work_dir = Path(d) / "disc"
            with self.assertRaisesRegex(FirehoseError, "USB write failure"):
                run_write_test(fh_disc, cfg_disc, work_dir, 0, ALLOWED_START_MIN, ALLOWED_COUNT, 8)
            self.assertTrue((work_dir / "original_target.bin").exists())
            state = json.loads((work_dir / "state.json").read_text())
            self.assertEqual(state["stage"], "backup_saved")
            tr_ok = tr_disc.clone_after_reboot()
            fh_ok, cfg_ok = self._init_writer(tr_ok)
            ro_res = run_restore_only(fh_ok, cfg_ok, work_dir / "original_target.bin", 0, ALLOWED_START_MIN, ALLOWED_COUNT, 8)
            self.assertEqual(ro_res["readback_sha256"], state["original_sha256"])

        tr_short = StatefulMockFirehoseTransport(short_write=True)
        fh_short, cfg_short = self._init_writer(tr_short)
        with self.assertRaisesRegex(FirehoseError, "Short USB write"):
            fh_short.program_sectors(cfg_short, 0, ALLOWED_START_MIN, build_test_pattern())

        tr_zlp_to = StatefulMockFirehoseTransport(zlp_error=SaharaError("USB write error: [Errno 110] Operation timed out"))
        fh_zlp_to, cfg_zlp_to = self._init_writer(tr_zlp_to)
        fh_zlp_to.program_sectors(cfg_zlp_to, 0, ALLOWED_START_MIN, build_test_pattern())

        tr_zlp_err = StatefulMockFirehoseTransport(zlp_error=SaharaError("USB write error: [Errno 19] No such device"))
        fh_zlp_err, cfg_zlp_err = self._init_writer(tr_zlp_err)
        with self.assertRaisesRegex(FirehoseError, "USB ZLP failure"):
            fh_zlp_err.program_sectors(cfg_zlp_err, 0, ALLOWED_START_MIN, build_test_pattern())

        tr_nak = StatefulMockFirehoseTransport(nak_program=True)
        fh_nak, cfg_nak = self._init_writer(tr_nak)
        with self.assertRaisesRegex(FirehoseError, "rejected"):
            fh_nak.program_sectors(cfg_nak, 0, ALLOWED_START_MIN, build_test_pattern())

        tr_bad_geom = StatefulMockFirehoseTransport(total_blocks=123456)
        fh_bg, cfg_bg = self._init_writer(tr_bad_geom)
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaisesRegex(FirehoseError, "Unexpected target storage"):
                run_write_test(fh_bg, cfg_bg, Path(d) / "bg", 0, ALLOWED_START_MIN, ALLOWED_COUNT, 8)

    def test_detects_corrupted_neighbor_after_reconnect(self):
        tr1 = StatefulMockFirehoseTransport()
        fh1, cfg1 = self._init_writer(tr1)
        with tempfile.TemporaryDirectory() as d:
            work_dir = Path(d) / "n_corr"
            run_write_test(fh1, cfg1, work_dir, 0, ALLOWED_START_MIN, ALLOWED_COUNT, 8)
            tr2 = tr1.clone_after_reboot()
            tr2.sectors[(0, ALLOWED_START_MIN - 1)] = b"\xFE" * SECTOR_SIZE
            fh2, cfg2 = self._init_writer(tr2)
            with self.assertRaisesRegex(FirehoseError, "Neighboring guard sector mismatch"):
                run_verify_and_restore(fh2, cfg2, work_dir, 0, ALLOWED_START_MIN, ALLOWED_COUNT)


if __name__ == "__main__":
    unittest.main()
