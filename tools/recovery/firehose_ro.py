#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 KontikiOS contributors

"""Strictly read-only Qualcomm Sahara + Firehose client for Kon-Tiki 2 validation."""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import hashlib
import json
import os
from pathlib import Path
import struct
import sys
import time
from typing import Any
import xml.etree.ElementTree as ET

from sahara_id import (
    CMD_END_TRANSFER,
    CMD_HELLO_REQ,
    CMD_HELLO_RSP,
    CMD_RESET_STATE_MACHINE,
    MODE_IMAGE_TX_PENDING,
    PyUSBTransport,
    SAHARA_ERRORS,
    SAHARA_PID,
    SAHARA_VID,
    SaharaError,
    Transport,
    build_hello_rsp,
    parse_end_transfer,
    parse_hello_req,
)

# Add missing Sahara constants locally so sahara_id remains minimal
CMD_READ_DATA = 0x03
CMD_DONE_REQ = 0x05
CMD_DONE_RSP = 0x06
CMD_READ_DATA_64 = 0x12

SECTOR_SIZE = 512
DEFAULT_CHUNK_SECTORS = 2048  # 1 MiB per Firehose <read> transaction


class FirehoseError(RuntimeError):
    """Raised on Firehose protocol, XML, or readback errors."""


@dataclass
class FirehoseConfig:
    target_name: str
    memory_name: str
    version: str
    max_payload_to_target: int
    max_payload_from_target: int
    max_xml_size: int
    sector_size: int
    zlp_aware_host: int


@dataclass
class StorageInfo:
    total_blocks: int
    block_size: int
    page_size: int
    num_physical: int
    manufacturer_id: int
    serial_num: str
    fw_version: str
    mem_type: str
    prod_name: str


def verify_loader_sha256(path: Path, expected_sha256: str) -> bytes:
    data = path.read_bytes()
    actual = hashlib.sha256(data).hexdigest().lower()
    if actual != expected_sha256.lower():
        raise FirehoseError(f"Loader SHA-256 mismatch: expected {expected_sha256}, got {actual}")
    return data


def sahara_upload_programmer(transport: Transport, loader_bytes: bytes) -> str:
    """Upload an explicitly verified programmer via Sahara IMAGE_TX_PENDING."""
    first = transport.read(512, timeout_ms=1000)
    if not first:
        # Probe if Firehose is already running before sending Sahara state-machine reset.
        transport.write(b'<?xml version="1.0" ?><data><nop value="ping" /></data>', timeout_ms=2000)
        probe = transport.read(4096, timeout_ms=1500)
        if b"<?xml" in probe or b"<data>" in probe:
            return f"already_firehose:{probe.decode('utf-8', errors='replace')}"
        transport.write(struct.pack("<2I", CMD_RESET_STATE_MACHINE, 8), timeout_ms=2000)
        first = transport.read(512, timeout_ms=2000)
    if not first:
        raise SaharaError("Timed out waiting for SAHARA_HELLO_REQ")
    if b"<?xml" in first:
        return "firehose"
    hello = parse_hello_req(first)
    host_ver = 2 if hello.version >= 2 else hello.version
    transport.write(build_hello_rsp(version=host_ver, version_min=1, mode=MODE_IMAGE_TX_PENDING))

    chunks_sent = 0
    while True:
        pkt = transport.read(512, timeout_ms=3000)
        if not pkt:
            raise SaharaError("Timed out waiting for Sahara read request")
        if b"<?xml" in pkt:
            return "firehose"
        if len(pkt) < 8:
            raise SaharaError(f"Short Sahara packet ({len(pkt)} B)")
        cmd, _ = struct.unpack_from("<2I", pkt, 0)
        if cmd == CMD_READ_DATA:
            if len(pkt) < 20:
                raise SaharaError("Short SAHARA_READ_DATA")
            _, _, image_id, offset, length = struct.unpack_from("<5I", pkt, 0)
        elif cmd == CMD_READ_DATA_64:
            if len(pkt) < 32:
                raise SaharaError("Short SAHARA_64BIT_MEMORY_READ_DATA")
            _, _, image_id, offset, length = struct.unpack_from("<2I3Q", pkt, 0)
        elif cmd == CMD_END_TRANSFER:
            _, status = parse_end_transfer(pkt)
            if status != 0:
                raise SaharaError(f"Sahara upload rejected: {SAHARA_ERRORS.get(status, hex(status))}")
            transport.write(struct.pack("<2I", CMD_DONE_REQ, 8))
            done_rsp = transport.read(512, timeout_ms=3000)
            if len(done_rsp) < 8:
                raise SaharaError("No SAHARA_DONE_RSP received")
            dcmd, _ = struct.unpack_from("<2I", done_rsp, 0)
            if dcmd != CMD_DONE_RSP:
                raise SaharaError(f"Expected SAHARA_DONE_RSP (0x6), got {dcmd:#x}")
            return f"uploaded({chunks_sent} chunks)"
        else:
            raise SaharaError(f"Unexpected Sahara cmd {cmd:#x} during upload")

        if offset + length > len(loader_bytes):
            slice_bytes = loader_bytes[offset:] + b"\xff" * (offset + length - len(loader_bytes))
        else:
            slice_bytes = loader_bytes[offset:offset + length]
        transport.write(slice_bytes, timeout_ms=5000)
        chunks_sent += 1


class FirehoseClient:
    """Read-only Firehose XML client (only nop, configure, getstorageinfo, read)."""

    def __init__(self, transport: Transport) -> None:
        self.tr = transport
        self._rx_buf = bytearray()
        self.logs: list[str] = []

    def _read_xml_packets(self, timeout_ms: int = 3000) -> list[ET.Element]:
        deadline = time.monotonic() + timeout_ms / 1000.0
        while True:
            end_idx = self._rx_buf.find(b"</data>")
            if end_idx != -1:
                packet_bytes = bytes(self._rx_buf[:end_idx + len(b"</data>")])
                del self._rx_buf[:end_idx + len(b"</data>")]
                start_idx = packet_bytes.find(b"<?xml")
                if start_idx == -1:
                    start_idx = packet_bytes.find(b"<data")
                if start_idx == -1:
                    raise FirehoseError(f"Malformed XML buffer: {packet_bytes!r}")
                xml_text = packet_bytes[start_idx:].decode("utf-8", errors="replace")
                root = ET.fromstring(xml_text)
                return list(root)
            remaining_ms = max(50, int((deadline - time.monotonic()) * 1000))
            chunk = self.tr.read(4096, timeout_ms=remaining_ms)
            if chunk:
                self._rx_buf.extend(chunk)
            elif time.monotonic() >= deadline:
                raise FirehoseError("Timed out waiting for Firehose XML response")

    def _wait_response(self, timeout_ms: int = 5000) -> tuple[dict[str, str], list[str]]:
        logs: list[str] = []
        deadline = time.monotonic() + timeout_ms / 1000.0
        while True:
            rem = max(50, int((deadline - time.monotonic()) * 1000))
            elements = self._read_xml_packets(timeout_ms=rem)
            for elem in elements:
                if elem.tag == "log":
                    val = elem.attrib.get("value", "")
                    logs.append(val)
                    self.logs.append(val)
                elif elem.tag == "response":
                    return dict(elem.attrib), logs
            if time.monotonic() >= deadline:
                raise FirehoseError("Timed out waiting for <response> tag")

    def drain_initial(self) -> list[str]:
        """Drain any banner logs emitted immediately after programmer startup."""
        drained: list[str] = []
        for _ in range(8):
            chunk = self.tr.read(4096, timeout_ms=250)
            if not chunk:
                break
            self._rx_buf.extend(chunk)
            while b"</data>" in self._rx_buf:
                for elem in self._read_xml_packets(timeout_ms=250):
                    if elem.tag == "log":
                        val = elem.attrib.get("value", "")
                        drained.append(val)
                        self.logs.append(val)
        return drained

    def nop(self) -> list[str]:
        self.tr.write(b'<?xml version="1.0" ?><data><nop value="ping" /></data>')
        resp, logs = self._wait_response(timeout_ms=5000)
        if resp.get("value") != "ACK":
            raise FirehoseError(f"<nop /> failed: {resp} logs={logs}")
        return logs

    def configure(self, memory_name: str = "eMMC", max_payload: int = 1048576) -> FirehoseConfig:
        payload = max_payload
        for attempt in range(3):
            cmd = (
                '<?xml version="1.0" encoding="UTF-8" ?><data>'
                f'<configure MemoryName="{memory_name}" Verbose="0" AlwaysValidate="0" '
                f'MaxDigestTableSizeInBytes="2048" MaxPayloadSizeToTargetInBytes="{payload}" '
                'ZLPAwareHost="1" SkipStorageInit="0" SkipWrite="0"/>'
                "</data>"
            ).encode("ascii")
            self.tr.write(cmd)
            resp, logs = self._wait_response(timeout_ms=5000)
            if resp.get("value") == "ACK":
                return FirehoseConfig(
                    target_name=resp.get("TargetName", ""),
                    memory_name=resp.get("MemoryName", memory_name),
                    version=resp.get("Version", ""),
                    max_payload_to_target=int(resp.get("MaxPayloadSizeToTargetInBytes", payload)),
                    max_payload_from_target=int(resp.get("MaxPayloadSizeFromTargetInBytes", 8192)),
                    max_xml_size=int(resp.get("MaxXMLSizeInBytes", 4096)),
                    sector_size=SECTOR_SIZE,
                    zlp_aware_host=int(resp.get("ZlpAwareHost", 1)),
                )
            supported = resp.get("MaxPayloadSizeToTargetInBytesSupported")
            if supported and int(supported) < payload:
                payload = int(supported)
                continue
            raise FirehoseError(f"<configure> failed (attempt {attempt + 1}): {resp} logs={logs}")
        raise FirehoseError("<configure> failed after payload negotiation retries")

    def get_storage_info(self, lun: int = 0, show_serial: bool = False) -> StorageInfo:
        if lun == 3:
            raise FirehoseError("Refusing access to LUN 3 (RPMB)")
        if lun < 0:
            raise ValueError("lun must be non-negative")
        cmd = f'<?xml version="1.0" ?><data><getstorageinfo physical_partition_number="{lun}"/></data>'.encode("ascii")
        self.tr.write(cmd)
        resp, logs = self._wait_response(timeout_ms=5000)
        if resp.get("value") != "ACK":
            raise FirehoseError(f"<getstorageinfo> failed: {resp} logs={logs}")
        for line in logs:
            if "storage_info" in line:
                raw_json = line.split("INFO:", 1)[-1].strip()
                parsed = json.loads(raw_json)["storage_info"]
                serial_raw = str(parsed.get("serial_num", ""))
                serial_out = serial_raw if show_serial else (
                    "REDACTED:" + hashlib.sha256(serial_raw.encode("ascii")).hexdigest()[:12]
                )
                return StorageInfo(
                    total_blocks=int(parsed["total_blocks"]),
                    block_size=int(parsed["block_size"]),
                    page_size=int(parsed["page_size"]),
                    num_physical=int(parsed["num_physical"]),
                    manufacturer_id=int(parsed["manufacturer_id"]),
                    serial_num=serial_out,
                    fw_version=str(parsed["fw_version"]),
                    mem_type=str(parsed["mem_type"]),
                    prod_name=str(parsed["prod_name"]),
                )
        raise FirehoseError(f"storage_info JSON not found in logs: {logs}")

    def read_sectors_bytes(self, lun: int, start_sector: int, num_sectors: int, sector_size: int = SECTOR_SIZE) -> bytes:
        buf = bytearray()
        self.read_sectors_stream(lun, start_sector, num_sectors, buf.extend, sector_size=sector_size)
        return bytes(buf)

    def read_sectors_stream(
        self,
        lun: int,
        start_sector: int,
        num_sectors: int,
        sink,
        *,
        sector_size: int = SECTOR_SIZE,
    ) -> int:
        if lun == 3:
            raise FirehoseError("Refusing read from LUN 3 (RPMB)")
        if lun < 0 or start_sector < 0 or num_sectors <= 0:
            raise ValueError("Invalid lun, start_sector, or num_sectors")
        if sector_size not in (512, 4096):
            raise ValueError(f"Unsupported sector_size={sector_size}")
        cmd = (
            '<?xml version="1.0" ?><data>'
            f'<read SECTOR_SIZE_IN_BYTES="{sector_size}" '
            f'num_partition_sectors="{num_sectors}" '
            f'physical_partition_number="{lun}" '
            f'start_sector="{start_sector}"/>'
            "</data>"
        ).encode("ascii")
        self.tr.write(cmd)
        resp, logs = self._wait_response(timeout_ms=5000)
        if resp.get("value") != "ACK" or resp.get("rawmode") != "true":
            raise FirehoseError(f"<read> rejected: {resp} logs={logs}")

        expected = num_sectors * sector_size
        received = 0
        if self._rx_buf:
            take = min(len(self._rx_buf), expected)
            sink(bytes(self._rx_buf[:take]))
            del self._rx_buf[:take]
            received += take

        empty_retries = 0
        while received < expected:
            to_read = min(1048576, expected - received)
            chunk = self.tr.read(to_read, timeout_ms=10000)
            if not chunk:
                empty_retries += 1
                if empty_retries <= 1:
                    continue
                raise FirehoseError(f"USB read timeout during <read>: {received}/{expected} bytes")
            empty_retries = 0
            if len(chunk) > expected - received:
                take = expected - received
                sink(chunk[:take])
                self._rx_buf.extend(chunk[take:])
                received += take
            else:
                sink(chunk)
                received += len(chunk)

        end_resp, end_logs = self._wait_response(timeout_ms=5000)
        if end_resp.get("value") != "ACK" or end_resp.get("rawmode") != "false":
            raise FirehoseError(f"<read> did not finish cleanly: {end_resp} logs={end_logs}")
        return received


def _write_state_atomic(state_path: Path, state: dict[str, Any]) -> None:
    tmp_path = state_path.with_suffix(state_path.suffix + ".tmp")
    tmp_path.write_text(json.dumps(state))
    os.replace(tmp_path, state_path)


def read_range_with_resume(
    fh: FirehoseClient,
    lun: int,
    start_sector: int,
    num_sectors: int,
    out_path: Path,
    *,
    chunk_sectors: int = DEFAULT_CHUNK_SECTORS,
    sector_size: int = SECTOR_SIZE,
    resume: bool = False,
    total_sectors: int | None = None,
    progress_every_bytes: int = 256 * 1024 * 1024,
) -> dict[str, Any]:
    """Read a sector range in chunks, supporting crash/USB-error resume."""
    if lun == 3:
        raise FirehoseError("Refusing read from LUN 3 (RPMB)")
    if lun < 0 or start_sector < 0 or num_sectors <= 0 or chunk_sectors <= 0:
        raise ValueError("Invalid sector range or chunk_sectors")
    if total_sectors is not None and start_sector + num_sectors > total_sectors:
        raise ValueError(
            f"Requested range [{start_sector}, {start_sector + num_sectors}) exceeds total_sectors={total_sectors}"
        )

    state_path = out_path.with_suffix(out_path.suffix + ".state.json")
    done_sectors = 0
    if resume and state_path.exists() and out_path.exists():
        state = json.loads(state_path.read_text())
        recorded_done = int(state.get("done_sectors", 0))
        if (
            state.get("lun") == lun
            and state.get("start_sector") == start_sector
            and state.get("num_sectors") == num_sectors
            and state.get("sector_size") == sector_size
            and 0 < recorded_done <= num_sectors
            and out_path.stat().st_size >= recorded_done * sector_size
        ):
            done_sectors = recorded_done

    mode = "r+b" if done_sectors > 0 else "wb"
    last_reported = done_sectors * sector_size
    with out_path.open(mode) as wf:
        if done_sectors > 0:
            wf.truncate(done_sectors * sector_size)
            wf.seek(done_sectors * sector_size)
        while done_sectors < num_sectors:
            cur_count = min(chunk_sectors, num_sectors - done_sectors)
            cur_start = start_sector + done_sectors
            fh.read_sectors_stream(lun, cur_start, cur_count, wf.write, sector_size=sector_size)
            wf.flush()
            done_sectors += cur_count
            _write_state_atomic(state_path, {
                "lun": lun,
                "start_sector": start_sector,
                "num_sectors": num_sectors,
                "sector_size": sector_size,
                "done_sectors": done_sectors,
            })
            done_bytes = done_sectors * sector_size
            if progress_every_bytes > 0 and (
                done_bytes - last_reported >= progress_every_bytes or done_sectors == num_sectors
            ):
                pct = 100.0 * done_sectors / num_sectors
                print(
                    f"[read_range] {out_path.name}: {done_sectors}/{num_sectors} sectors "
                    f"({done_bytes / (1024**2):.1f} MiB, {pct:.1f}%)",
                    file=sys.stderr,
                    flush=True,
                )
                last_reported = done_bytes

    expected_bytes = num_sectors * sector_size
    if out_path.stat().st_size != expected_bytes:
        raise FirehoseError(f"Output size mismatch: {out_path.stat().st_size} != {expected_bytes}")

    digest = hashlib.sha256()
    with out_path.open("rb") as rf:
        while blk := rf.read(1024 * 1024):
            digest.update(blk)
    if state_path.exists():
        state_path.unlink()
    return {
        "file": str(out_path),
        "lun": lun,
        "start_sector": start_sector,
        "num_sectors": num_sectors,
        "bytes": expected_bytes,
        "sha256": digest.hexdigest(),
    }


def _connect_and_init(args) -> tuple[PyUSBTransport, FirehoseClient, dict[str, Any]]:
    loader_bytes = verify_loader_sha256(args.loader, args.expected_sha256)
    tr = PyUSBTransport(vid=SAHARA_VID, pid=SAHARA_PID)
    sahara_status = "skipped"
    fh = FirehoseClient(tr)
    if not args.skip_sahara:
        sahara_status = sahara_upload_programmer(tr, loader_bytes)
        if sahara_status.startswith("already_firehose:"):
            initial_xml = sahara_status.split(":", 1)[1].encode("utf-8", errors="replace")
            fh._rx_buf.extend(initial_xml)
            sahara_status = "already_firehose"
            banner = fh.drain_initial()
            # Consume the ACK from the probe <nop /> if still in _rx_buf or wait briefly
            nop_logs = fh.nop()
            cfg = fh.configure(memory_name="eMMC")
            return tr, fh, {
                "sahara_status": sahara_status,
                "banner_logs": banner,
                "nop_logs": nop_logs,
                "configure": asdict(cfg),
            }
    banner = fh.drain_initial()
    nop_logs = fh.nop()
    cfg = fh.configure(memory_name="eMMC")
    return tr, fh, {
        "sahara_status": sahara_status,
        "banner_logs": banner,
        "nop_logs": nop_logs,
        "configure": asdict(cfg),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--loader", type=Path, required=True, help="Programmer ELF/bin path")
    parser.add_argument("--expected-sha256", required=True, help="Mandatory expected SHA-256 of loader")
    parser.add_argument("--skip-sahara", action="store_true", help="Skip Sahara upload if Firehose is already running")
    parser.add_argument("--show-serial", action="store_true", help="Include raw storage serial instead of redacted hash")

    subs = parser.add_subparsers(dest="cmd", required=True)
    prb = subs.add_parser("probe", help="Handshake, configure eMMC, and query storage info")
    prb.add_argument("--lun", type=int, default=0)

    rgpt = subs.add_parser("read-gpt", help="Read primary (34 sectors) and backup (33 sectors) GPT slices")
    rgpt.add_argument("--out-dir", type=Path, required=True)
    rgpt.add_argument("--total-sectors", type=int, required=True)

    rsec = subs.add_parser("read-sectors", help="Read sector range from physical partition (never LUN 3 / RPMB)")
    rsec.add_argument("--lun", type=int, default=0)
    rsec.add_argument("--start", type=int, required=True)
    rsec.add_argument("--count", type=int, required=True)
    rsec.add_argument("--chunk-sectors", type=int, default=DEFAULT_CHUNK_SECTORS)
    rsec.add_argument("--resume", action="store_true")
    rsec.add_argument("--out", type=Path, required=True)

    args = parser.parse_args()
    tr: PyUSBTransport | None = None
    try:
        tr, fh, meta = _connect_and_init(args)
        if args.cmd == "probe":
            info = fh.get_storage_info(lun=args.lun, show_serial=args.show_serial)
            meta["lun"] = args.lun
            meta["storage_info"] = asdict(info)
            print(json.dumps(meta, indent=2))
        elif args.cmd == "read-gpt":
            args.out_dir.mkdir(parents=True, exist_ok=True)
            info = fh.get_storage_info(lun=0, show_serial=args.show_serial)
            if info.total_blocks != args.total_sectors or info.block_size != SECTOR_SIZE:
                raise FirehoseError(
                    f"Storage geometry mismatch: reported {info.total_blocks}x{info.block_size}, "
                    f"expected {args.total_sectors}x{SECTOR_SIZE}"
                )
            p_res = read_range_with_resume(fh, 0, 0, 34, args.out_dir / "gpt_main0.bin")
            b_res = read_range_with_resume(fh, 0, args.total_sectors - 33, 33, args.out_dir / "gpt_backup0.bin")
            meta["storage_info"] = asdict(info)
            meta["primary_gpt"] = p_res
            meta["backup_gpt"] = b_res
            print(json.dumps(meta, indent=2))
        elif args.cmd == "read-sectors":
            args.out.parent.mkdir(parents=True, exist_ok=True)
            res = read_range_with_resume(
                fh,
                args.lun,
                args.start,
                args.count,
                args.out,
                chunk_sectors=args.chunk_sectors,
                resume=args.resume,
            )
            meta["read"] = res
            print(json.dumps(meta, indent=2))
    except Exception as exc:
        print(f"Firehose read-only failed: {exc}", file=sys.stderr)
        return 1
    finally:
        if tr is not None:
            tr.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
