# SPDX-License-Identifier: MIT
# Copyright (c) 2026 KontikiOS contributors

import hashlib
import json
from pathlib import Path
import struct
import tempfile
import unittest

from firehose_ro import (
    CMD_DONE_REQ,
    CMD_DONE_RSP,
    CMD_READ_DATA,
    FirehoseClient,
    FirehoseError,
    read_range_with_resume,
    sahara_upload_programmer,
    verify_loader_sha256,
)
from sahara_id import CMD_END_TRANSFER, CMD_HELLO_REQ


class FakeFirehoseTransport:
    def __init__(self, rx_items):
        self.rx_items = list(rx_items)
        self.tx_log = []

    def read(self, size: int = 4096, timeout_ms: int = 2000) -> bytes:
        if not self.rx_items:
            return b""
        item = self.rx_items.pop(0)
        if len(item) > size:
            self.rx_items.insert(0, item[size:])
            return item[:size]
        return item

    def write(self, data: bytes, timeout_ms: int = 2000) -> int:
        self.tx_log.append(data)
        return len(data)

    def close(self) -> None:
        pass


class FirehoseReadOnlyTest(unittest.TestCase):
    def test_verify_loader_sha256(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "loader.bin"
            p.write_bytes(b"ABCD")
            good = hashlib.sha256(b"ABCD").hexdigest()
            self.assertEqual(verify_loader_sha256(p, good), b"ABCD")
            with self.assertRaisesRegex(FirehoseError, "SHA-256"):
                verify_loader_sha256(p, "0" * 64)

    def test_sahara_upload(self):
        loader = b"0123456789ABCDEF"
        hello = struct.pack("<12I", CMD_HELLO_REQ, 48, 2, 1, 1024, 0, 0, 0, 0, 0, 0, 0)
        req1 = struct.pack("<5I", CMD_READ_DATA, 20, 0x0D, 4, 8)
        end_ok = struct.pack("<4I", CMD_END_TRANSFER, 16, 0x0D, 0)
        done_rsp = struct.pack("<2I", CMD_DONE_RSP, 8)
        tr = FakeFirehoseTransport([hello, req1, end_ok, done_rsp])
        res = sahara_upload_programmer(tr, loader)
        self.assertIn("1 chunks", res)
        self.assertEqual(tr.tx_log[1], b"456789AB")
        self.assertEqual(struct.unpack_from("<2I", tr.tx_log[2], 0), (CMD_DONE_REQ, 8))

    def test_configure_storage_info_and_read(self):
        payload_data = b"X" * 1024
        rx = [
            b'<?xml version="1.0" encoding="UTF-8" ?><data><log value="Supported Functions: nop read"/></data>',
            b'<?xml version="1.0" encoding="UTF-8" ?><data><response value="ACK" /></data>',
            b'<?xml version="1.0" encoding="UTF-8" ?><data><response value="NAK" MaxPayloadSizeToTargetInBytesSupported="32768" /></data>',
            b'<?xml version="1.0" encoding="UTF-8" ?><data><response value="ACK" TargetName="8996" MemoryName="eMMC" Version="1" MaxPayloadSizeToTargetInBytes="32768" MaxPayloadSizeFromTargetInBytes="4096" MaxXMLSizeInBytes="4096" ZlpAwareHost="1" /></data>',
            b'<?xml version="1.0" encoding="UTF-8" ?><data><log value=\'INFO: {"storage_info": {"total_blocks":61071360, "block_size":512, "page_size":512, "num_physical":3, "manufacturer_id":21, "serial_num":123456, "fw_version":"0x1", "mem_type":"eMMC", "prod_name":"DX68MB"}}\'/></data>',
            b'<?xml version="1.0" encoding="UTF-8" ?><data><response value="ACK" /></data>',
            b'<?xml version="1.0" encoding="UTF-8" ?><data><response value="ACK" rawmode="true" /></data>',
            payload_data[:512],
            payload_data[512:],
            b'<?xml version="1.0" encoding="UTF-8" ?><data><response value="ACK" rawmode="false" /></data>',
        ]
        tr = FakeFirehoseTransport(rx)
        fh = FirehoseClient(tr)
        fh.nop()
        cfg = fh.configure("eMMC")
        self.assertEqual(cfg.max_payload_to_target, 32768)
        info = fh.get_storage_info(0)
        self.assertEqual(info.total_blocks, 61071360)
        self.assertTrue(info.serial_num.startswith("REDACTED:"))
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "slice.bin"
            res = read_range_with_resume(fh, 0, 100, 2, out, chunk_sectors=2)
            self.assertEqual(res["bytes"], 1024)
            self.assertEqual(out.read_bytes(), payload_data)
            for tx in tr.tx_log:
                self.assertNotIn(b"<program", tx)
                self.assertNotIn(b"<erase", tx)
                self.assertNotIn(b"<patch", tx)

    def test_rpmb_guard_bounds_and_partial_chunk_resume(self):
        tr = FakeFirehoseTransport([])
        fh = FirehoseClient(tr)
        with self.assertRaisesRegex(FirehoseError, "RPMB"):
            fh.get_storage_info(3)
        with self.assertRaisesRegex(FirehoseError, "RPMB"):
            fh.read_sectors_bytes(3, 0, 1)
        with self.assertRaisesRegex(ValueError, "exceeds total_sectors"):
            read_range_with_resume(fh, 0, 10, 5, Path("/tmp/unused"), total_sectors=12)

        # Simulate crash mid-chunk: 1 sector checkpointed, 200 extra garbage bytes flushed after it
        sec1 = b"A" * 512
        sec2 = b"B" * 512
        rx = [
            b'<?xml version="1.0" encoding="UTF-8" ?><data><response value="ACK" rawmode="true" /></data>',
            sec2,
            b'<?xml version="1.0" encoding="UTF-8" ?><data><response value="ACK" rawmode="false" /></data>',
        ]
        tr2 = FakeFirehoseTransport(rx)
        fh2 = FirehoseClient(tr2)
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "part.bin"
            out.write_bytes(sec1 + b"GARBAGE_PARTIAL_CHUNK")
            out.with_suffix(".bin.state.json").write_text(json.dumps({
                "lun": 0, "start_sector": 0, "num_sectors": 2, "sector_size": 512, "done_sectors": 1
            }))
            res = read_range_with_resume(fh2, 0, 0, 2, out, chunk_sectors=1, resume=True, progress_every_bytes=0)
            self.assertEqual(res["bytes"], 1024)
            self.assertEqual(out.read_bytes(), sec1 + sec2)
            self.assertFalse(out.with_suffix(".bin.state.json").exists())


if __name__ == "__main__":
    unittest.main()
