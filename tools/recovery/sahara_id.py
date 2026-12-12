#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 KontikiOS contributors

"""Read-only Qualcomm Sahara identification tool (never uploads a programmer)."""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import hashlib
import json
import struct
import sys
from typing import Protocol


SAHARA_VID = 0x05C6
SAHARA_PID = 0x9008

CMD_HELLO_REQ = 0x01
CMD_HELLO_RSP = 0x02
CMD_END_TRANSFER = 0x04
CMD_RESET_REQ = 0x07
CMD_RESET_RSP = 0x08
CMD_CMD_READY = 0x0B
CMD_SWITCH_MODE = 0x0C
CMD_EXECUTE_REQ = 0x0D
CMD_EXECUTE_RSP = 0x0E
CMD_EXECUTE_DATA = 0x0F
CMD_RESET_STATE_MACHINE = 0x13

MODE_IMAGE_TX_PENDING = 0x00
MODE_IMAGE_TX_COMPLETE = 0x01
MODE_MEMORY_DEBUG = 0x02
MODE_COMMAND = 0x03

EXEC_NOP = 0x00
EXEC_SERIAL_NUM_READ = 0x01
EXEC_MSM_HW_ID_READ = 0x02
EXEC_OEM_PK_HASH_READ = 0x03
EXEC_GET_SBL_VERSION = 0x07
EXEC_GET_CMD_ID_LIST = 0x08
EXEC_READ_CHIP_ID_V3 = 0x0A

SAHARA_ERRORS = {
    0x00: "SAHARA_STATUS_SUCCESS",
    0x01: "SAHARA_NAK_INVALID_CMD",
    0x02: "SAHARA_NAK_PROTOCOL_MISMATCH",
    0x03: "SAHARA_NAK_INVALID_TARGET_PROTOCOL",
    0x04: "SAHARA_NAK_INVALID_HOST_PROTOCOL",
    0x05: "SAHARA_NAK_INVALID_PACKET_SIZE",
    0x18: "SAHARA_NAK_INVALID_HOST_MODE",
    0x1C: "SAHARA_NAK_INVALID_MODE_SWITCH",
    0x1D: "SAHARA_NAK_CMD_EXEC_FAILURE",
    0x1E: "SAHARA_NAK_EXEC_CMD_INVALID_PARAM",
    0x1F: "SAHARA_NAK_EXEC_CMD_UNSUPPORTED",
    0x20: "SAHARA_NAK_EXEC_DATA_INVALID_CLIENT_CMD",
}

KNOWN_MSM_IDS = {
    0x000460E1: "MSM8953",
    0x000AC0E1: "SDM630",
    0x000CC0E1: "SDM636",
    0x000A50E1: "SDM855",
}


class SaharaError(RuntimeError):
    """Raised on Sahara protocol or USB transport errors."""


class Transport(Protocol):
    def read(self, size: int = 4096, timeout_ms: int = 2000) -> bytes: ...
    def write(self, data: bytes, timeout_ms: int = 2000) -> int: ...
    def close(self) -> None: ...


class PyUSBTransport:
    """Minimal libusb1 bulk transport for Qualcomm EDL 05c6:9008."""

    def __init__(self, vid: int = SAHARA_VID, pid: int = SAHARA_PID) -> None:
        import usb.backend.libusb1
        import usb.core
        import usb.util

        self._usb_core = usb.core
        self._usb_util = usb.util
        backend = usb.backend.libusb1.get_backend(find_library=lambda _: "libusb-1.0.so")
        dev = usb.core.find(idVendor=vid, idProduct=pid, backend=backend)
        if dev is None:
            raise SaharaError(f"USB device {vid:04x}:{pid:04x} not found")
        self.dev = dev
        self._intf_num = 0
        self._detached = False

        try:
            cfg = dev.get_active_configuration()
        except usb.core.USBError:
            dev.set_configuration()
            cfg = dev.get_active_configuration()

        ep_in = None
        ep_out = None
        for itf in cfg:
            if itf.bInterfaceClass == 0xFF:
                self._intf_num = itf.bInterfaceNumber
                for ep in itf:
                    if usb.util.endpoint_direction(ep.bEndpointAddress) == usb.util.ENDPOINT_IN:
                        ep_in = ep
                    elif usb.util.endpoint_direction(ep.bEndpointAddress) == usb.util.ENDPOINT_OUT:
                        ep_out = ep
                if ep_in is not None and ep_out is not None:
                    break
        if ep_in is None or ep_out is None:
            raise SaharaError("Could not find vendor bulk IN/OUT endpoints")

        try:
            if dev.is_kernel_driver_active(self._intf_num):
                dev.detach_kernel_driver(self._intf_num)
                self._detached = True
        except (NotImplementedError, usb.core.USBError):
            pass

        usb.util.claim_interface(dev, self._intf_num)
        self.ep_in = ep_in
        self.ep_out = ep_out

    def read(self, size: int = 4096, timeout_ms: int = 2000) -> bytes:
        try:
            return bytes(self.ep_in.read(size, timeout=timeout_ms))
        except self._usb_core.USBTimeoutError:
            return b""
        except self._usb_core.USBError as exc:
            if getattr(exc, "errno", None) == 110:
                return b""
            raise SaharaError(f"USB read error: {exc}") from exc

    def write(self, data: bytes, timeout_ms: int = 2000) -> int:
        try:
            return int(self.ep_out.write(data, timeout=timeout_ms))
        except self._usb_core.USBError as exc:
            raise SaharaError(f"USB write error: {exc}") from exc

    def close(self) -> None:
        try:
            self._usb_util.release_interface(self.dev, self._intf_num)
        except Exception:
            pass
        if self._detached:
            try:
                self.dev.attach_kernel_driver(self._intf_num)
            except Exception:
                pass
        self._usb_util.dispose_resources(self.dev)


@dataclass
class HelloRequest:
    version: int
    version_supported: int
    cmd_packet_length: int
    mode: int


@dataclass
class SaharaReport:
    sahara_version: int
    sahara_version_supported: int
    cmd_packet_length: int
    initial_mode: int
    hwid_hex: str | None
    msm_id_hex: str | None
    msm_name: str | None
    oem_id_hex: str | None
    model_id_hex: str | None
    pk_hash_hex: str | None
    pk_hash_raw_len: int | None
    serial_hex: str | None
    serial_sha256_prefix: str | None
    sbl_version_hex: str | None
    supported_exec_cmds: list[int] | None
    notes: list[str]


def parse_hello_req(data: bytes) -> HelloRequest:
    if len(data) < 48:
        raise SaharaError(f"Short HELLO_REQ ({len(data)} bytes)")
    cmd, length, ver, ver_sup, pkt_len, mode = struct.unpack_from("<6I", data, 0)
    if cmd != CMD_HELLO_REQ or length < 48:
        raise SaharaError(f"Unexpected packet while expecting HELLO_REQ: cmd={cmd:#x} len={length}")
    return HelloRequest(version=ver, version_supported=ver_sup, cmd_packet_length=pkt_len, mode=mode)


def build_hello_rsp(version: int, version_min: int = 1, max_cmd_len: int = 0, mode: int = MODE_COMMAND) -> bytes:
    return struct.pack("<12I", CMD_HELLO_RSP, 48, version, version_min, max_cmd_len, mode, 1, 2, 3, 4, 5, 6)


def parse_end_transfer(data: bytes) -> tuple[int, int]:
    if len(data) < 16:
        raise SaharaError(f"Short END_TRANSFER ({len(data)} bytes)")
    _, _, image_id, status = struct.unpack_from("<4I", data, 0)
    return image_id, status


def deduplicate_pkhash(raw: bytes) -> str:
    if not raw:
        return ""
    if len(raw) >= 32 and len(raw) % 32 == 0 and all(raw[i:i + 32] == raw[:32] for i in range(0, len(raw), 32)):
        return raw[:32].hex()
    if len(raw) >= 48 and len(raw) % 48 == 0 and all(raw[i:i + 48] == raw[:48] for i in range(0, len(raw), 48)):
        return raw[:48].hex()
    if len(raw) > 8:
        idx = raw[4:].find(raw[:4])
        if idx != -1 and (idx + 4) in (32, 48):
            return raw[:idx + 4].hex()
    return raw.hex()


def exec_sahara_cmd(transport: Transport, client_cmd: int) -> tuple[bytes | None, int | None]:
    transport.write(struct.pack("<3I", CMD_EXECUTE_REQ, 12, client_cmd))
    rsp = transport.read(512)
    if len(rsp) < 8:
        raise SaharaError(f"No response to EXECUTE_REQ {client_cmd:#x}")
    cmd, length = struct.unpack_from("<2I", rsp, 0)
    if cmd == CMD_END_TRANSFER:
        _, status = parse_end_transfer(rsp)
        return None, status
    if cmd != CMD_EXECUTE_RSP or len(rsp) < 16:
        raise SaharaError(f"Unexpected response to EXECUTE_REQ {client_cmd:#x}: cmd={cmd:#x} len={length}")
    _, _, rsp_cmd, data_len = struct.unpack_from("<4I", rsp, 0)
    if rsp_cmd != client_cmd:
        raise SaharaError(f"Mismatched EXECUTE_RSP cmd {rsp_cmd:#x} != {client_cmd:#x}")
    transport.write(struct.pack("<3I", CMD_EXECUTE_DATA, 12, client_cmd))
    payload = bytearray()
    while len(payload) < data_len:
        chunk = transport.read(max(data_len - len(payload), 512))
        if not chunk:
            break
        payload.extend(chunk)
    if len(payload) < data_len:
        raise SaharaError(f"Short EXECUTE_DATA payload for {client_cmd:#x}: got {len(payload)}/{data_len}")
    return bytes(payload[:data_len]), None


def identify_device(
    transport: Transport,
    *,
    show_serial: bool = False,
    switch_back_to_command: bool = True,
) -> SaharaReport:
    notes: list[str] = []
    hello_raw = transport.read(512, timeout_ms=1000)
    if not hello_raw:
        # If a prior Sahara session left the state machine waiting, try resetting it cleanly.
        transport.write(struct.pack("<2I", CMD_RESET_STATE_MACHINE, 8))
        hello_raw = transport.read(512, timeout_ms=2000)
    if not hello_raw:
        raise SaharaError("Timed out waiting for SAHARA_HELLO_REQ (device may already be past Sahara handshake)")
    if b"<?xml" in hello_raw:
        raise SaharaError("Device is already in Firehose XML mode, not Sahara mode")
    hello = parse_hello_req(hello_raw)
    if hello.mode != MODE_IMAGE_TX_PENDING:
        notes.append(f"Initial Sahara mode was {hello.mode:#x}, expected 0x0 (IMAGE_TX_PENDING)")

    host_ver = 2 if hello.version >= 2 else hello.version
    transport.write(build_hello_rsp(version=host_ver, version_min=1, mode=MODE_COMMAND))
    ready = transport.read(512)
    if len(ready) < 8:
        raise SaharaError("No response after SAHARA_HELLO_RSP (SAHARA_MODE_COMMAND)")
    cmd, _ = struct.unpack_from("<2I", ready, 0)
    if cmd == CMD_END_TRANSFER:
        _, status = parse_end_transfer(ready)
        raise SaharaError(f"Target rejected command mode: {SAHARA_ERRORS.get(status, hex(status))}")
    if cmd != CMD_CMD_READY:
        raise SaharaError(f"Expected SAHARA_CMD_READY (0xb), got {cmd:#x}")

    serial_hex: str | None = None
    serial_sha256_prefix: str | None = None
    raw_serial, err = exec_sahara_cmd(transport, EXEC_SERIAL_NUM_READ)
    if raw_serial is not None:
        val = int.from_bytes(raw_serial, "little")
        serial_sha256_prefix = hashlib.sha256(f"{val:08x}".encode("ascii")).hexdigest()[:16]
        serial_hex = f"0x{val:08x}" if show_serial else "REDACTED"
    else:
        notes.append(f"SERIAL_NUM_READ failed: {SAHARA_ERRORS.get(err or -1, hex(err or 0))}")

    hwid_hex = msm_id_hex = msm_name = oem_id_hex = model_id_hex = None
    raw_hwid, err = exec_sahara_cmd(transport, EXEC_MSM_HW_ID_READ)
    if raw_hwid is not None and len(raw_hwid) >= 8:
        hwid_val = int.from_bytes(raw_hwid[:8], "little")
        hwid_hex = f"0x{hwid_val:016x}"
        msm_id = (hwid_val >> 32) & 0xFFFFFFFF
        oem_id = (hwid_val >> 16) & 0xFFFF
        model_id = hwid_val & 0xFFFF
        msm_id_hex = f"0x{msm_id:08x}"
        msm_name = KNOWN_MSM_IDS.get(msm_id)
        oem_id_hex = f"0x{oem_id:04x}"
        model_id_hex = f"0x{model_id:04x}"
    else:
        notes.append(f"MSM_HW_ID_READ failed: {SAHARA_ERRORS.get(err or -1, hex(err or 0))}")

    pk_hash_hex = None
    pk_hash_raw_len = None
    raw_pk, err = exec_sahara_cmd(transport, EXEC_OEM_PK_HASH_READ)
    if raw_pk is not None:
        pk_hash_raw_len = len(raw_pk)
        pk_hash_hex = f"0x{deduplicate_pkhash(raw_pk)}"
    else:
        notes.append(f"OEM_PK_HASH_READ failed: {SAHARA_ERRORS.get(err or -1, hex(err or 0))}")

    sbl_version_hex = None
    raw_sbl, err = exec_sahara_cmd(transport, EXEC_GET_SBL_VERSION)
    if raw_sbl is not None:
        sbl_val = int.from_bytes(raw_sbl, "little")
        sbl_version_hex = f"0x{sbl_val:08x}"
    else:
        notes.append(f"GET_SBL_VERSION unavailable: {SAHARA_ERRORS.get(err or -1, hex(err or 0))}")

    supported_cmds: list[int] | None = None
    raw_cmds, err = exec_sahara_cmd(transport, EXEC_GET_CMD_ID_LIST)
    if raw_cmds is not None and len(raw_cmds) % 4 == 0:
        supported_cmds = list(struct.unpack(f"<{len(raw_cmds) // 4}I", raw_cmds))
    elif err is not None:
        notes.append(f"GET_CMD_ID_LIST unavailable: {SAHARA_ERRORS.get(err, hex(err))}")

    if switch_back_to_command:
        transport.write(struct.pack("<2I", CMD_RESET_STATE_MACHINE, 8))

    return SaharaReport(
        sahara_version=hello.version,
        sahara_version_supported=hello.version_supported,
        cmd_packet_length=hello.cmd_packet_length,
        initial_mode=hello.mode,
        hwid_hex=hwid_hex,
        msm_id_hex=msm_id_hex,
        msm_name=msm_name,
        oem_id_hex=oem_id_hex,
        model_id_hex=model_id_hex,
        pk_hash_hex=pk_hash_hex,
        pk_hash_raw_len=pk_hash_raw_len,
        serial_hex=serial_hex,
        serial_sha256_prefix=serial_sha256_prefix,
        sbl_version_hex=sbl_version_hex,
        supported_exec_cmds=supported_cmds,
        notes=notes,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--vid", type=lambda x: int(x, 16), default=SAHARA_VID)
    parser.add_argument("--pid", type=lambda x: int(x, 16), default=SAHARA_PID)
    parser.add_argument("--show-serial", action="store_true", help="Print chip serial instead of redacting")
    parser.add_argument("--no-switch", action="store_true", help="Do not send SAHARA_SWITCH_MODE at exit")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    args = parser.parse_args()

    transport: PyUSBTransport | None = None
    try:
        transport = PyUSBTransport(vid=args.vid, pid=args.pid)
        report = identify_device(
            transport,
            show_serial=args.show_serial,
            switch_back_to_command=not args.no_switch,
        )
    except Exception as exc:
        print(f"Sahara identification failed: {exc}", file=sys.stderr)
        return 1
    finally:
        if transport is not None:
            transport.close()

    if args.json:
        print(json.dumps(asdict(report), indent=2))
    else:
        print(f"Sahara protocol version : {report.sahara_version} (min supported: {report.sahara_version_supported})")
        print(f"Cmd packet length       : {report.cmd_packet_length}")
        print(f"Initial Sahara mode     : {report.initial_mode:#x}")
        print(f"HWID                    : {report.hwid_hex}")
        print(f"MSM_ID                  : {report.msm_id_hex} ({report.msm_name or 'unknown'})")
        print(f"OEM_ID / MODEL_ID       : {report.oem_id_hex} / {report.model_id_hex}")
        print(f"OEM PK_HASH             : {report.pk_hash_hex} (raw {report.pk_hash_raw_len} B)")
        print(f"Serial number           : {report.serial_hex} (sha256[:16]={report.serial_sha256_prefix})")
        print(f"SBL software version    : {report.sbl_version_hex}")
        if report.supported_exec_cmds is not None:
            print("Supported exec cmds     :", ", ".join(f"{c:#x}" for c in report.supported_exec_cmds))
        for note in report.notes:
            print(f"Note: {note}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
