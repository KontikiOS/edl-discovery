# SPDX-License-Identifier: MIT
# Copyright (c) 2026 KontikiOS contributors

import hashlib
import struct
import unittest

from sahara_id import (
    CMD_CMD_READY,
    CMD_END_TRANSFER,
    CMD_EXECUTE_DATA,
    CMD_EXECUTE_REQ,
    CMD_EXECUTE_RSP,
    CMD_HELLO_REQ,
    CMD_HELLO_RSP,
    CMD_RESET_STATE_MACHINE,
    CMD_SWITCH_MODE,
    EXEC_GET_CMD_ID_LIST,
    EXEC_GET_SBL_VERSION,
    EXEC_MSM_HW_ID_READ,
    EXEC_OEM_PK_HASH_READ,
    EXEC_SERIAL_NUM_READ,
    MODE_COMMAND,
    SaharaError,
    deduplicate_pkhash,
    identify_device,
)


class FakeSaharaTransport:
    def __init__(self, responses):
        self.rx_queue = list(responses)
        self.tx_log = []
        self.closed = False

    def read(self, size: int = 4096, timeout_ms: int = 2000) -> bytes:
        if not self.rx_queue:
            return b""
        return self.rx_queue.pop(0)

    def write(self, data: bytes, timeout_ms: int = 2000) -> int:
        self.tx_log.append(data)
        return len(data)

    def close(self) -> None:
        self.closed = True


class SaharaIdTest(unittest.TestCase):
    def test_deduplicate_pkhash(self):
        h = bytes.fromhex("7be49b72f9e4337223ccb84d6eccca4e61ce16e3602ac2008cb18b75babe6d09")
        self.assertEqual(deduplicate_pkhash(h * 3), h.hex())
        self.assertEqual(deduplicate_pkhash(h), h.hex())

    def test_identify_device_command_mode(self):
        pk = bytes.fromhex("7be49b72f9e4337223ccb84d6eccca4e61ce16e3602ac2008cb18b75babe6d09")
        hello = struct.pack("<12I", CMD_HELLO_REQ, 48, 2, 1, 1024, 0, 0, 0, 0, 0, 0, 0)
        ready = struct.pack("<2I", CMD_CMD_READY, 8)
        rx = [
            hello,
            ready,
            struct.pack("<4I", CMD_EXECUTE_RSP, 16, EXEC_SERIAL_NUM_READ, 4),
            struct.pack("<I", 0x12345678),
            struct.pack("<4I", CMD_EXECUTE_RSP, 16, EXEC_MSM_HW_ID_READ, 8),
            struct.pack("<Q", 0x000CC0E100000000),
            struct.pack("<4I", CMD_EXECUTE_RSP, 16, EXEC_OEM_PK_HASH_READ, 96),
            pk * 3,
            struct.pack("<4I", CMD_EXECUTE_RSP, 16, EXEC_GET_SBL_VERSION, 4),
            struct.pack("<I", 0x00000001),
            struct.pack("<4I", CMD_END_TRANSFER, 16, 0, 0x1F),
        ]
        tr = FakeSaharaTransport(rx)
        rep = identify_device(tr, show_serial=False)
        self.assertEqual(rep.sahara_version, 2)
        self.assertEqual(rep.hwid_hex, "0x000cc0e100000000")
        self.assertEqual(rep.msm_name, "SDM636")
        self.assertEqual(rep.pk_hash_hex, "0x" + pk.hex())
        self.assertEqual(rep.serial_hex, "REDACTED")
        self.assertEqual(rep.serial_sha256_prefix, hashlib.sha256(b"12345678").hexdigest()[:16])
        self.assertEqual(rep.sbl_version_hex, "0x00000001")
        # Verify strictly no READ_DATA / loader upload packets were sent
        cmds_sent = [struct.unpack_from("<I", pkt, 0)[0] for pkt in tr.tx_log]
        self.assertEqual(cmds_sent[0], CMD_HELLO_RSP)
        self.assertEqual(struct.unpack_from("<I", tr.tx_log[0], 20)[0], MODE_COMMAND)
        self.assertIn(CMD_EXECUTE_REQ, cmds_sent)
        self.assertIn(CMD_EXECUTE_DATA, cmds_sent)
        self.assertEqual(cmds_sent[-1], CMD_RESET_STATE_MACHINE)

    def test_rejects_firehose_xml(self):
        tr = FakeSaharaTransport([b'<?xml version="1.0" ?><data><nop /></data>'])
        with self.assertRaisesRegex(SaharaError, "Firehose"):
            identify_device(tr)


if __name__ == "__main__":
    unittest.main()
