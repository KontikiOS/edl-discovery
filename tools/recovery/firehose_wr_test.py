#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 KontikiOS contributors

"""Strictly range-bounded Firehose write/restore validation utility.

This module is separate from firehose_ro.py so read-only tools remain
structurally write-free. It permits ONLY <program> (never <erase>, <patch>,
repartition, sanitize, or EXT_CSD commands) on a single hard-coded LBA window
inside the verified all-zero center of GPT partition 'rawdump' (LUN 0).
"""

from __future__ import annotations

import argparse
from dataclasses import asdict
import hashlib
import json
import os
from pathlib import Path
import struct
import sys
import tempfile
from typing import Any

from firehose_ro import (
    DEFAULT_CHUNK_SECTORS,
    FirehoseClient,
    FirehoseConfig,
    FirehoseError,
    SECTOR_SIZE,
    StorageInfo,
    read_range_with_resume,
    sahara_upload_programmer,
    verify_loader_sha256,
)
from sahara_id import PyUSBTransport, SAHARA_PID, SAHARA_VID, SaharaError
from verify_backup import verify_gpt


# Verified Kon-Tiki 2 eMMC geometry and programmer hash (see EDL_RECOVERY_REPORT.md)
EXPECTED_TOTAL_BLOCKS = 61071360
EXPECTED_BLOCK_SIZE = 512
EXPECTED_PROD_NAME = "DX68MB"
EXPECTED_LOADER_SHA256 = "b3e409558677f9b280fed7851e8cc66f0079ad78ef0b07519a3a98d86c14d41b"

# Strict single-window allowlist: exact 4 KiB center of 'rawdump'
# rawdump: LBA 10223616..10485759 (262144 sectors = 134,217,728 B = 128 MiB, 0x138000000..0x140000000)
# target:  LBA 10354688..10354695 (8 sectors = 4,096 B = 4 KiB, 0x13c000000..0x13c001000)
ALLOWED_LUN = 0
ALLOWED_PARTITION_NAME = "rawdump"
ALLOWED_PART_FIRST_LBA = 10223616
ALLOWED_PART_LAST_LBA = 10485759
ALLOWED_PART_COUNT = ALLOWED_PART_LAST_LBA - ALLOWED_PART_FIRST_LBA + 1  # 262144
ALLOWED_PART_BYTES = ALLOWED_PART_COUNT * SECTOR_SIZE  # 134217728
ALLOWED_START_MIN = 10354688
ALLOWED_COUNT = 8
ALLOWED_END_MAX = ALLOWED_START_MIN + ALLOWED_COUNT  # 10354696 (exclusive)
DEFAULT_GUARD_SECTORS = 8


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest().lower()


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as rf:
        while blk := rf.read(1024 * 1024):
            h.update(blk)
    return h.hexdigest().lower()


def _atomic_write_bytes(path: Path, data: bytes) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("wb") as wf:
        wf.write(data)
        wf.flush()
        os.fsync(wf.fileno())
    os.replace(tmp, path)


def _atomic_write_json(path: Path, obj: dict[str, Any]) -> None:
    _atomic_write_bytes(path, json.dumps(obj, indent=2, sort_keys=True).encode("utf-8") + b"\n")


def describe_lba_geometry(
    start_sector: int = ALLOWED_START_MIN,
    num_sectors: int = ALLOWED_COUNT,
    guard_sectors: int = DEFAULT_GUARD_SECTORS,
) -> dict[str, Any]:
    """Return exact LBA and byte-offset arithmetic for rawdump, target window, and guards."""
    validate_write_bounds(ALLOWED_LUN, start_sector, num_sectors)
    if guard_sectors < 0 or start_sector - guard_sectors < ALLOWED_PART_FIRST_LBA:
        raise FirehoseError("Invalid left guard range")
    if start_sector + num_sectors + guard_sectors - 1 > ALLOWED_PART_LAST_LBA:
        raise FirehoseError("Invalid right guard range")

    def _span(first_lba: int, count: int) -> dict[str, Any]:
        byte_start = first_lba * SECTOR_SIZE
        byte_end_excl = (first_lba + count) * SECTOR_SIZE
        return {
            "first_lba": first_lba,
            "last_lba": first_lba + count - 1,
            "sectors": count,
            "bytes": count * SECTOR_SIZE,
            "byte_start": byte_start,
            "byte_end_exclusive": byte_end_excl,
            "byte_start_hex": hex(byte_start),
            "byte_end_exclusive_hex": hex(byte_end_excl),
        }

    return {
        "sector_size": SECTOR_SIZE,
        "partition": ALLOWED_PARTITION_NAME,
        "rawdump": _span(ALLOWED_PART_FIRST_LBA, ALLOWED_PART_COUNT),
        "target": _span(start_sector, num_sectors),
        "left_guard": _span(start_sector - guard_sectors, guard_sectors),
        "right_guard": _span(start_sector + num_sectors, guard_sectors),
        "left_margin_sectors": start_sector - ALLOWED_PART_FIRST_LBA,
        "right_margin_sectors": ALLOWED_PART_LAST_LBA - (start_sector + num_sectors - 1),
    }


def parse_confirm_range(spec: str) -> tuple[int, int, int]:
    """Parse --confirm-range 'LUN:START:COUNT' and verify it matches allowed bounds."""
    parts = spec.strip().split(":")
    if len(parts) != 3:
        raise FirehoseError(f"Invalid --confirm-range {spec!r}; expected LUN:START:COUNT")
    try:
        lun, start, count = (int(parts[0]), int(parts[1]), int(parts[2]))
    except ValueError as exc:
        raise FirehoseError(f"Non-integer --confirm-range {spec!r}") from exc
    validate_write_bounds(lun, start, count)
    if start != ALLOWED_START_MIN or count != ALLOWED_COUNT:
        raise FirehoseError(
            f"--confirm-range {lun}:{start}:{count} does not match approved range "
            f"{ALLOWED_LUN}:{ALLOWED_START_MIN}:{ALLOWED_COUNT}"
        )
    return lun, start, count


def validate_write_bounds(lun: int, start_sector: int, num_sectors: int) -> None:
    """Enforce hard-coded LUN/LBA/size limits before any write operation."""
    if lun == 3:
        raise FirehoseError("Refusing write to LUN 3 (RPMB)")
    if lun != ALLOWED_LUN:
        raise FirehoseError(f"Refusing write to LUN {lun}: only LUN {ALLOWED_LUN} is allowed")
    if num_sectors <= 0 or num_sectors > ALLOWED_COUNT:
        raise FirehoseError(f"Refusing write of {num_sectors} sectors (allowed 1..{ALLOWED_COUNT})")
    if start_sector < ALLOWED_START_MIN or start_sector + num_sectors > ALLOWED_END_MAX:
        raise FirehoseError(
            f"Refusing out-of-bounds write LBA {start_sector}..{start_sector + num_sectors - 1}; "
            f"allowed window is {ALLOWED_START_MIN}..{ALLOWED_END_MAX - 1}"
        )


def _extract_gpt_partition(gpt_main: bytes, partition_name: str) -> tuple[int, int, int]:
    """Extract (first_lba, last_lba, attrs) from verified primary GPT bytes."""
    hdr = gpt_main[SECTOR_SIZE : 2 * SECTOR_SIZE]
    entries_lba, num_entries, entry_size = struct.unpack_from("<QII", hdr, 72)
    entries_bytes = gpt_main[entries_lba * SECTOR_SIZE : entries_lba * SECTOR_SIZE + num_entries * entry_size]
    for i in range(num_entries):
        rec = entries_bytes[i * entry_size : (i + 1) * entry_size]
        if rec[:16] == b"\x00" * 16:
            continue
        first_lba, last_lba, attrs = struct.unpack_from("<QQQ", rec, 32)
        name = rec[56:128].decode("utf-16-le", errors="replace").split("\x00", 1)[0]
        if name == partition_name:
            return first_lba, last_lba, attrs
    raise FirehoseError(f"Partition {partition_name!r} not found in live GPT")


def read_and_verify_both_gpts(
    fh: FirehoseClient,
    total_blocks: int,
    *,
    work_dir: Path | None = None,
    tag: str = "check",
) -> dict[str, Any]:
    """Read primary + backup GPT from device, verify CRCs & consistency, and verify rawdump."""
    gpt_main = fh.read_sectors_bytes(0, 0, 34, sector_size=SECTOR_SIZE)
    gpt_backup = fh.read_sectors_bytes(0, total_blocks - 33, 33, sector_size=SECTOR_SIZE)

    with tempfile.TemporaryDirectory() as tmp_d:
        base_dir = work_dir if work_dir is not None else Path(tmp_d)
        main_path = base_dir / f"gpt_main_{tag}.bin"
        backup_path = base_dir / f"gpt_backup_{tag}.bin"
        _atomic_write_bytes(main_path, gpt_main)
        _atomic_write_bytes(backup_path, gpt_backup)
        try:
            part_count = verify_gpt(main_path, backup_path, total_blocks)
        except Exception as exc:
            raise FirehoseError(f"Both-GPT verification failed ({tag}): {exc}") from exc

    first_lba, last_lba, attrs = _extract_gpt_partition(gpt_main, ALLOWED_PARTITION_NAME)
    if first_lba != ALLOWED_PART_FIRST_LBA or last_lba != ALLOWED_PART_LAST_LBA:
        raise FirehoseError(
            f"Live GPT {ALLOWED_PARTITION_NAME!r} mismatch: {first_lba}..{last_lba}, "
            f"expected {ALLOWED_PART_FIRST_LBA}..{ALLOWED_PART_LAST_LBA}"
        )
    return {
        "tag": tag,
        "partition_count": part_count,
        "primary_sha256": _sha256_bytes(gpt_main),
        "backup_sha256": _sha256_bytes(gpt_backup),
        "rawdump_first_lba": first_lba,
        "rawdump_last_lba": last_lba,
        "rawdump_attrs": hex(attrs),
    }


def verify_target_geometry_and_gpt(
    fh: FirehoseClient,
    lun: int,
    start_sector: int,
    num_sectors: int,
    guard_sectors: int,
    *,
    work_dir: Path | None = None,
    gpt_tag: str = "check",
    show_serial: bool = False,
) -> tuple[StorageInfo, dict[str, Any]]:
    """Verify live eMMC geometry, both GPTs (CRC + mirror), and window+guards inside rawdump."""
    info = fh.get_storage_info(lun=lun, show_serial=show_serial)
    if (
        info.total_blocks != EXPECTED_TOTAL_BLOCKS
        or info.block_size != EXPECTED_BLOCK_SIZE
        or info.prod_name != EXPECTED_PROD_NAME
    ):
        raise FirehoseError(
            f"Unexpected target storage: blocks={info.total_blocks} bs={info.block_size} "
            f"prod={info.prod_name!r}; expected {EXPECTED_TOTAL_BLOCKS}x{EXPECTED_BLOCK_SIZE} "
            f"prod={EXPECTED_PROD_NAME!r}"
        )
    gpt_info = read_and_verify_both_gpts(fh, info.total_blocks, work_dir=work_dir, tag=gpt_tag)
    span_start = start_sector - guard_sectors
    span_end = start_sector + num_sectors + guard_sectors - 1
    if span_start < ALLOWED_PART_FIRST_LBA or span_end > ALLOWED_PART_LAST_LBA:
        raise FirehoseError(
            f"Window+guards {span_start}..{span_end} exceed {ALLOWED_PARTITION_NAME!r} "
            f"{ALLOWED_PART_FIRST_LBA}..{ALLOWED_PART_LAST_LBA}"
        )
    return info, gpt_info


def verify_rawdump_exact_match(path_a: Path, path_b: Path, expected_size: int = ALLOWED_PART_BYTES) -> None:
    """Confirm two full rawdump images match byte-for-byte."""
    if path_a.stat().st_size != expected_size or path_b.stat().st_size != expected_size:
        raise FirehoseError(
            f"rawdump size mismatch: {path_a.stat().st_size} vs {path_b.stat().st_size} (expected {expected_size})"
        )
    pos = 0
    with path_a.open("rb") as fa, path_b.open("rb") as fb:
        while pos < expected_size:
            ba = fa.read(1024 * 1024)
            bb = fb.read(1024 * 1024)
            if ba != bb:
                for idx, (x, y) in enumerate(zip(ba, bb)):
                    if x != y:
                        abs_off = pos + idx
                        lba = ALLOWED_PART_FIRST_LBA + (abs_off // SECTOR_SIZE)
                        raise FirehoseError(
                            f"rawdump byte mismatch at partition offset {abs_off} (LBA {lba}): "
                            f"{x:#04x} != {y:#04x}"
                        )
            pos += len(ba)


def verify_rawdump_only_window_changed(
    pre_path: Path,
    post_path: Path,
    *,
    rel_offset: int,
    expected_window_bytes: bytes,
    expected_size: int = ALLOWED_PART_BYTES,
) -> None:
    """Confirm ONLY [rel_offset, rel_offset + len(expected_window_bytes)) changed inside rawdump."""
    win_len = len(expected_window_bytes)
    if pre_path.stat().st_size != expected_size or post_path.stat().st_size != expected_size:
        raise FirehoseError("rawdump size mismatch during diff verification")
    if rel_offset < 0 or rel_offset + win_len > expected_size:
        raise FirehoseError("Window offset out of rawdump bounds")

    pos = 0
    with pre_path.open("rb") as fa, post_path.open("rb") as fb:
        while pos < expected_size:
            take = min(1024 * 1024, expected_size - pos)
            ba = fa.read(take)
            bb = fb.read(take)
            if ba != bb:
                # Any difference must fall strictly inside [rel_offset, rel_offset + win_len)
                for idx in range(len(ba)):
                    abs_off = pos + idx
                    if rel_offset <= abs_off < rel_offset + win_len:
                        continue
                    if ba[idx] != bb[idx]:
                        lba = ALLOWED_PART_FIRST_LBA + (abs_off // SECTOR_SIZE)
                        raise FirehoseError(
                            f"Unexpected rawdump modification outside permitted window at partition offset "
                            f"{abs_off} (LBA {lba}): {ba[idx]:#04x} -> {bb[idx]:#04x}"
                        )
            # Inside target window, verify post_path matches expected pattern bytes
            win_lo = max(pos, rel_offset)
            win_hi = min(pos + len(bb), rel_offset + win_len)
            if win_lo < win_hi:
                slice_post = bb[win_lo - pos : win_hi - pos]
                slice_exp = expected_window_bytes[win_lo - rel_offset : win_hi - rel_offset]
                if slice_post != slice_exp:
                    raise FirehoseError("rawdump target window bytes do not match written test pattern")
            pos += len(ba)


def build_test_pattern(
    start_sector: int = ALLOWED_START_MIN,
    num_sectors: int = ALLOWED_COUNT,
    sector_size: int = SECTOR_SIZE,
) -> bytes:
    """Create deterministic per-sector stamped test data (same size as target window)."""
    if sector_size != SECTOR_SIZE:
        raise ValueError(f"Unsupported sector_size={sector_size}")
    out = bytearray()
    for idx in range(num_sectors):
        lba = start_sector + idx
        header = f"KONOS-EDL-WR-TEST|IDX={idx}|LBA={lba}|".encode("ascii")
        seed = hashlib.sha256(f"KonOS-EDL-WR-{lba}".encode("ascii")).digest()
        sector = bytearray(header)
        while len(sector) < sector_size:
            take = min(len(seed), sector_size - len(sector))
            sector.extend(seed[:take])
        out.extend(sector[:sector_size])
    return bytes(out)


def _is_timeout_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    return "timed out" in msg or "timeout" in msg or "errno 110" in msg


class BoundedFirehoseWriter(FirehoseClient):
    """FirehoseClient subclass with tightly bounded <program> and clean <power>."""

    def program_sectors(
        self,
        cfg: FirehoseConfig,
        lun: int,
        start_sector: int,
        data: bytes,
        *,
        sector_size: int = SECTOR_SIZE,
    ) -> dict[str, Any]:
        if sector_size != SECTOR_SIZE:
            raise FirehoseError(f"Unsupported sector_size={sector_size}")
        if not data or len(data) % sector_size != 0:
            raise FirehoseError(f"Payload length {len(data)} must be a positive multiple of {sector_size}")
        num_sectors = len(data) // sector_size
        validate_write_bounds(lun, start_sector, num_sectors)

        cmd = (
            '<?xml version="1.0" ?><data>\n'
            f'<program SECTOR_SIZE_IN_BYTES="{sector_size}" '
            f'num_partition_sectors="{num_sectors}" '
            f'physical_partition_number="{lun}" '
            f'start_sector="{start_sector}" />\n'
            "</data>"
        ).encode("ascii")
        self.tr.write(cmd, timeout_ms=5000)
        resp, ack_logs = self._wait_response(timeout_ms=5000)
        if resp.get("value") != "ACK" or resp.get("rawmode") != "true":
            raise FirehoseError(f"<program> rejected before data phase: {resp} logs={ack_logs}")

        max_chunk = max(sector_size, min(cfg.max_payload_to_target, 32768))
        max_chunk -= max_chunk % sector_size
        pos = 0
        chunks = 0
        while pos < len(data):
            chunk = data[pos : pos + max_chunk]
            try:
                written = self.tr.write(chunk, timeout_ms=5000)
            except SaharaError as exc:
                raise FirehoseError(f"USB write failure during <program> at offset {pos}: {exc}") from exc
            if written != len(chunk):
                raise FirehoseError(f"Short USB write during <program>: wrote {written}/{len(chunk)} bytes")
            pos += len(chunk)
            chunks += 1
            if cfg.zlp_aware_host == 1:
                try:
                    self.tr.write(b"", timeout_ms=200)
                except SaharaError as exc:
                    if not _is_timeout_error(exc):
                        raise FirehoseError(f"USB ZLP failure during <program>: {exc}") from exc

        end_resp, end_logs = self._wait_response(timeout_ms=10000)
        if end_resp.get("value") != "ACK" or end_resp.get("rawmode") != "false":
            raise FirehoseError(f"<program> did not finish cleanly: {end_resp} logs={end_logs}")

        return {
            "lun": lun,
            "start_sector": start_sector,
            "num_sectors": num_sectors,
            "bytes": len(data),
            "chunks": chunks,
            "sha256": _sha256_bytes(data),
            "logs": end_logs,
        }

    def power_reset(self, mode: str = "reset") -> dict[str, Any]:
        """Request SoC reset/power-off; does not guarantee full eMMC VCC/VCCQ power cut on battery."""
        if mode not in ("reset", "off", "edl"):
            raise ValueError(f"Unsupported power mode: {mode}")
        cmd = f'<?xml version="1.0" ?><data><power value="{mode}" /></data>'.encode("ascii")
        self.tr.write(cmd, timeout_ms=5000)
        resp, logs = self._wait_response(timeout_ms=5000)
        if resp.get("value") != "ACK":
            raise FirehoseError(f"<power value={mode!r}/> failed: {resp} logs={logs}")
        return {
            "mode": mode,
            "logs": logs,
            "warning": "Device power/reset over USB restarts the SoC/Firehose session and does not guarantee full eMMC power loss while battery/USB remains connected.",
        }


def _read_window_and_guards(
    fh: FirehoseClient,
    lun: int,
    start_sector: int,
    num_sectors: int,
    guard_sectors: int,
) -> tuple[bytes, bytes, bytes]:
    left = (
        fh.read_sectors_bytes(lun, start_sector - guard_sectors, guard_sectors, sector_size=SECTOR_SIZE)
        if guard_sectors > 0
        else b""
    )
    target = fh.read_sectors_bytes(lun, start_sector, num_sectors, sector_size=SECTOR_SIZE)
    right = (
        fh.read_sectors_bytes(lun, start_sector + num_sectors, guard_sectors, sector_size=SECTOR_SIZE)
        if guard_sectors > 0
        else b""
    )
    return left, target, right


def run_preflight(
    fh: BoundedFirehoseWriter,
    lun: int,
    start_sector: int,
    num_sectors: int,
    guard_sectors: int,
    *,
    show_serial: bool = False,
    read_full_rawdump: bool = True,
) -> dict[str, Any]:
    validate_write_bounds(lun, start_sector, num_sectors)
    geom = describe_lba_geometry(start_sector, num_sectors, guard_sectors)
    info, gpt_info = verify_target_geometry_and_gpt(
        fh, lun, start_sector, num_sectors, guard_sectors, gpt_tag="preflight", show_serial=show_serial
    )
    left, target, right = _read_window_and_guards(fh, lun, start_sector, num_sectors, guard_sectors)
    rawdump_sha = None
    if read_full_rawdump:
        with tempfile.TemporaryDirectory() as tmp_d:
            rd_path = Path(tmp_d) / "rawdump_preflight.bin"
            rd_res = read_range_with_resume(
                fh,
                ALLOWED_LUN,
                ALLOWED_PART_FIRST_LBA,
                ALLOWED_PART_COUNT,
                rd_path,
                chunk_sectors=DEFAULT_CHUNK_SECTORS,
                progress_every_bytes=32 * 1024 * 1024,
            )
            rawdump_sha = rd_res["sha256"]
    return {
        "mode": "preflight",
        "geometry": geom,
        "storage_info": asdict(info),
        "gpt_check": gpt_info,
        "target_all_zero": all(b == 0 for b in target),
        "left_guard_all_zero": all(b == 0 for b in left),
        "right_guard_all_zero": all(b == 0 for b in right),
        "target_sha256": _sha256_bytes(target),
        "left_guard_sha256": _sha256_bytes(left),
        "right_guard_sha256": _sha256_bytes(right),
        "rawdump_full_sha256": rawdump_sha,
    }


def run_write_test(
    fh: BoundedFirehoseWriter,
    cfg: FirehoseConfig,
    work_dir: Path,
    lun: int,
    start_sector: int,
    num_sectors: int,
    guard_sectors: int,
    *,
    show_serial: bool = False,
) -> dict[str, Any]:
    validate_write_bounds(lun, start_sector, num_sectors)
    geom = describe_lba_geometry(start_sector, num_sectors, guard_sectors)
    state_path = work_dir / "state.json"
    if state_path.exists():
        raise FirehoseError(
            f"Refusing to overwrite existing {state_path}; use a fresh --work-dir or run verify-and-restore"
        )
    work_dir.mkdir(parents=True, exist_ok=True)

    info, gpt_pre = verify_target_geometry_and_gpt(
        fh, lun, start_sector, num_sectors, guard_sectors, work_dir=work_dir, gpt_tag="pre", show_serial=show_serial
    )

    # Full rawdump baseline before any write
    rawdump_pre_path = work_dir / "rawdump_pre.bin"
    rd_pre = read_range_with_resume(
        fh,
        ALLOWED_LUN,
        ALLOWED_PART_FIRST_LBA,
        ALLOWED_PART_COUNT,
        rawdump_pre_path,
        chunk_sectors=DEFAULT_CHUNK_SECTORS,
        progress_every_bytes=32 * 1024 * 1024,
    )

    left_pre, orig_target, right_pre = _read_window_and_guards(
        fh, lun, start_sector, num_sectors, guard_sectors
    )
    pattern = build_test_pattern(start_sector=start_sector, num_sectors=num_sectors, sector_size=SECTOR_SIZE)
    if pattern == orig_target:
        raise FirehoseError("Generated test pattern unexpectedly matches original target bytes")

    orig_sha = _sha256_bytes(orig_target)
    pat_sha = _sha256_bytes(pattern)
    left_sha = _sha256_bytes(left_pre)
    right_sha = _sha256_bytes(right_pre)

    _atomic_write_bytes(work_dir / "original_target.bin", orig_target)
    _atomic_write_bytes(work_dir / "left_guard_pre.bin", left_pre)
    _atomic_write_bytes(work_dir / "right_guard_pre.bin", right_pre)
    _atomic_write_bytes(work_dir / "pattern.bin", pattern)

    state: dict[str, Any] = {
        "stage": "backup_saved",
        "lun": lun,
        "start_sector": start_sector,
        "num_sectors": num_sectors,
        "guard_sectors": guard_sectors,
        "geometry": geom,
        "storage_info": asdict(info),
        "gpt_pre": gpt_pre,
        "rawdump_pre_sha256": rd_pre["sha256"],
        "original_sha256": orig_sha,
        "pattern_sha256": pat_sha,
        "left_guard_pre_sha256": left_sha,
        "right_guard_pre_sha256": right_sha,
    }
    _atomic_write_json(state_path, state)

    prog_res = fh.program_sectors(cfg, lun, start_sector, pattern, sector_size=SECTOR_SIZE)
    state["stage"] = "pattern_programmed"
    state["program_result"] = prog_res
    _atomic_write_json(state_path, state)

    left_post, target_post, right_post = _read_window_and_guards(
        fh, lun, start_sector, num_sectors, guard_sectors
    )
    if _sha256_bytes(target_post) != pat_sha:
        raise FirehoseError(
            f"Immediate readback mismatch after <program>: got {_sha256_bytes(target_post)}, "
            f"expected {pat_sha}; original backup preserved at {work_dir / 'original_target.bin'}"
        )
    if _sha256_bytes(left_post) != left_sha or _sha256_bytes(right_post) != right_sha:
        raise FirehoseError("Neighboring guard sector changed during <program>!")

    # Read entire rawdump post-write and prove ONLY the 4096 permitted bytes changed
    rawdump_pw_path = work_dir / "rawdump_post_write.bin"
    rd_pw = read_range_with_resume(
        fh,
        ALLOWED_LUN,
        ALLOWED_PART_FIRST_LBA,
        ALLOWED_PART_COUNT,
        rawdump_pw_path,
        chunk_sectors=DEFAULT_CHUNK_SECTORS,
        progress_every_bytes=32 * 1024 * 1024,
    )
    rel_offset = (start_sector - ALLOWED_PART_FIRST_LBA) * SECTOR_SIZE
    verify_rawdump_only_window_changed(
        rawdump_pre_path,
        rawdump_pw_path,
        rel_offset=rel_offset,
        expected_window_bytes=pattern,
    )

    gpt_pw = read_and_verify_both_gpts(fh, info.total_blocks, work_dir=work_dir, tag="post_write")
    if (
        gpt_pw["primary_sha256"] != gpt_pre["primary_sha256"]
        or gpt_pw["backup_sha256"] != gpt_pre["backup_sha256"]
    ):
        raise FirehoseError("Primary or Backup GPT changed during <program>!")

    state["stage"] = "immediate_readback_verified"
    state["immediate_readback_sha256"] = _sha256_bytes(target_post)
    state["left_guard_post_write_sha256"] = _sha256_bytes(left_post)
    state["right_guard_post_write_sha256"] = _sha256_bytes(right_post)
    state["rawdump_post_write_sha256"] = rd_pw["sha256"]
    state["rawdump_only_permitted_4096_changed"] = True
    state["gpt_post_write"] = gpt_pw
    _atomic_write_json(state_path, state)
    return state


def run_verify_and_restore(
    fh: BoundedFirehoseWriter,
    cfg: FirehoseConfig,
    work_dir: Path,
    lun: int,
    start_sector: int,
    num_sectors: int,
    *,
    show_serial: bool = False,
) -> dict[str, Any]:
    state_path = work_dir / "state.json"
    if not state_path.exists():
        raise FirehoseError(f"Missing {state_path}; cannot verify and restore without saved backup")
    state = json.loads(state_path.read_text(encoding="utf-8"))
    if (state.get("lun"), state.get("start_sector"), state.get("num_sectors")) != (
        lun,
        start_sector,
        num_sectors,
    ):
        raise FirehoseError("CLI target does not match saved state.json range")

    guard_sectors = int(state["guard_sectors"])
    orig_bytes = (work_dir / "original_target.bin").read_bytes()
    pat_bytes = (work_dir / "pattern.bin").read_bytes()
    rawdump_pre_path = work_dir / "rawdump_pre.bin"
    if not rawdump_pre_path.exists():
        raise FirehoseError(f"Missing baseline {rawdump_pre_path}")
    if _sha256_file(rawdump_pre_path) != state["rawdump_pre_sha256"]:
        raise FirehoseError("Baseline rawdump_pre.bin SHA-256 mismatch vs state.json")
    if _sha256_bytes(orig_bytes) != state["original_sha256"]:
        raise FirehoseError("Backup file original_target.bin SHA-256 mismatch vs state.json")
    if _sha256_bytes(pat_bytes) != state["pattern_sha256"]:
        raise FirehoseError("Pattern file pattern.bin SHA-256 mismatch vs state.json")

    info, gpt_reconn = verify_target_geometry_and_gpt(
        fh, lun, start_sector, num_sectors, guard_sectors, work_dir=work_dir, gpt_tag="reconnect", show_serial=show_serial
    )

    left_reconn, target_reconn, right_reconn = _read_window_and_guards(
        fh, lun, start_sector, num_sectors, guard_sectors
    )
    if _sha256_bytes(target_reconn) != state["pattern_sha256"]:
        raise FirehoseError(
            f"Reconnect persistence mismatch: got {_sha256_bytes(target_reconn)}, "
            f"expected {state['pattern_sha256']}"
        )
    if (
        _sha256_bytes(left_reconn) != state["left_guard_pre_sha256"]
        or _sha256_bytes(right_reconn) != state["right_guard_pre_sha256"]
    ):
        raise FirehoseError("Neighboring guard sector mismatch after reconnect!")

    restore_res = fh.program_sectors(cfg, lun, start_sector, orig_bytes, sector_size=SECTOR_SIZE)
    left_final, target_final, right_final = _read_window_and_guards(
        fh, lun, start_sector, num_sectors, guard_sectors
    )
    if _sha256_bytes(target_final) != state["original_sha256"]:
        raise FirehoseError(
            f"Final restore readback mismatch: got {_sha256_bytes(target_final)}, "
            f"expected {state['original_sha256']}"
        )
    if (
        _sha256_bytes(left_final) != state["left_guard_pre_sha256"]
        or _sha256_bytes(right_final) != state["right_guard_pre_sha256"]
    ):
        raise FirehoseError("Neighboring guard sector changed during restore!")

    # Read entire rawdump after restore and verify byte-for-byte + SHA-256 match with baseline
    rawdump_pr_path = work_dir / "rawdump_post_restore.bin"
    rd_pr = read_range_with_resume(
        fh,
        ALLOWED_LUN,
        ALLOWED_PART_FIRST_LBA,
        ALLOWED_PART_COUNT,
        rawdump_pr_path,
        chunk_sectors=DEFAULT_CHUNK_SECTORS,
        progress_every_bytes=32 * 1024 * 1024,
    )
    verify_rawdump_exact_match(rawdump_pre_path, rawdump_pr_path)
    if rd_pr["sha256"] != state["rawdump_pre_sha256"]:
        raise FirehoseError(
            f"Full rawdump SHA-256 mismatch after restore: {rd_pr['sha256']} != {state['rawdump_pre_sha256']}"
        )

    # Re-verify CRC32 and exact hashes of BOTH primary and backup GPT after restore
    gpt_final = read_and_verify_both_gpts(fh, info.total_blocks, work_dir=work_dir, tag="post_restore")
    gpt_pre = state["gpt_pre"]
    if (
        gpt_final["primary_sha256"] != gpt_pre["primary_sha256"]
        or gpt_final["backup_sha256"] != gpt_pre["backup_sha256"]
    ):
        raise FirehoseError("Primary or Backup GPT changed after restore!")

    state["stage"] = "restored_and_verified"
    state["gpt_reconnect"] = gpt_reconn
    state["reconnect_note"] = (
        "Verified persistence across fresh Sahara/Firehose session reconnect; "
        "soft/USB reset alone does not prove full eMMC VCC/VCCQ power loss."
    )
    state["reconnect_readback_sha256"] = _sha256_bytes(target_reconn)
    state["restore_result"] = restore_res
    state["final_readback_sha256"] = _sha256_bytes(target_final)
    state["left_guard_final_sha256"] = _sha256_bytes(left_final)
    state["right_guard_final_sha256"] = _sha256_bytes(right_final)
    state["rawdump_post_restore_sha256"] = rd_pr["sha256"]
    state["rawdump_byte_exact_restored"] = True
    state["gpt_post_restore"] = gpt_final
    _atomic_write_json(state_path, state)
    return state


def run_verify_post_restore(
    fh: BoundedFirehoseWriter,
    work_dir: Path,
    lun: int,
    start_sector: int,
    num_sectors: int,
    *,
    show_serial: bool = False,
) -> dict[str, Any]:
    """Second EDL restart check: verify restored original bytes & full rawdump persist."""
    state_path = work_dir / "state.json"
    if not state_path.exists():
        raise FirehoseError(f"Missing {state_path}")
    state = json.loads(state_path.read_text(encoding="utf-8"))
    if state.get("stage") not in ("restored_and_verified", "post_restore_persistence_verified"):
        raise FirehoseError(
            f"Expected stage 'restored_and_verified' before verify-post-restore, got {state.get('stage')!r}"
        )
    if (state.get("lun"), state.get("start_sector"), state.get("num_sectors")) != (
        lun,
        start_sector,
        num_sectors,
    ):
        raise FirehoseError("CLI target does not match saved state.json range")

    guard_sectors = int(state["guard_sectors"])
    rawdump_pre_path = work_dir / "rawdump_pre.bin"
    if _sha256_file(rawdump_pre_path) != state["rawdump_pre_sha256"]:
        raise FirehoseError("Baseline rawdump_pre.bin SHA-256 mismatch vs state.json")

    info, gpt_reconn2 = verify_target_geometry_and_gpt(
        fh, lun, start_sector, num_sectors, guard_sectors, work_dir=work_dir, gpt_tag="post_restore_reconn", show_serial=show_serial
    )
    gpt_pre = state["gpt_pre"]
    if (
        gpt_reconn2["primary_sha256"] != gpt_pre["primary_sha256"]
        or gpt_reconn2["backup_sha256"] != gpt_pre["backup_sha256"]
    ):
        raise FirehoseError("Primary or Backup GPT changed after post-restore EDL restart!")

    left_2, target_2, right_2 = _read_window_and_guards(
        fh, lun, start_sector, num_sectors, guard_sectors
    )
    if _sha256_bytes(target_2) != state["original_sha256"]:
        raise FirehoseError(
            f"Post-restore persistence mismatch: got {_sha256_bytes(target_2)}, expected {state['original_sha256']}"
        )
    if (
        _sha256_bytes(left_2) != state["left_guard_pre_sha256"]
        or _sha256_bytes(right_2) != state["right_guard_pre_sha256"]
    ):
        raise FirehoseError("Neighboring guard sector mismatch after post-restore EDL restart!")

    rawdump_reconn2_path = work_dir / "rawdump_post_restore_reconn.bin"
    rd_reconn2 = read_range_with_resume(
        fh,
        ALLOWED_LUN,
        ALLOWED_PART_FIRST_LBA,
        ALLOWED_PART_COUNT,
        rawdump_reconn2_path,
        chunk_sectors=DEFAULT_CHUNK_SECTORS,
        progress_every_bytes=32 * 1024 * 1024,
    )
    verify_rawdump_exact_match(rawdump_pre_path, rawdump_reconn2_path)
    if rd_reconn2["sha256"] != state["rawdump_pre_sha256"]:
        raise FirehoseError(
            f"Full rawdump SHA-256 mismatch after second EDL restart: "
            f"{rd_reconn2['sha256']} != {state['rawdump_pre_sha256']}"
        )

    state["stage"] = "post_restore_persistence_verified"
    state["gpt_post_restore_reconnect"] = gpt_reconn2
    state["rawdump_post_restore_reconnect_sha256"] = rd_reconn2["sha256"]
    state["rawdump_post_restore_reconnect_byte_exact"] = True
    state["target_post_restore_reconnect_sha256"] = _sha256_bytes(target_2)
    _atomic_write_json(state_path, state)
    return state


def run_restore_only(
    fh: BoundedFirehoseWriter,
    cfg: FirehoseConfig,
    backup_path: Path,
    lun: int,
    start_sector: int,
    num_sectors: int,
    guard_sectors: int,
    *,
    show_serial: bool = False,
) -> dict[str, Any]:
    validate_write_bounds(lun, start_sector, num_sectors)
    orig_bytes = backup_path.read_bytes()
    if len(orig_bytes) != num_sectors * SECTOR_SIZE:
        raise FirehoseError(f"Backup size {len(orig_bytes)} != {num_sectors * SECTOR_SIZE}")
    verify_target_geometry_and_gpt(
        fh, lun, start_sector, num_sectors, guard_sectors, gpt_tag="restore_only_pre", show_serial=show_serial
    )
    orig_sha = _sha256_bytes(orig_bytes)
    restore_res = fh.program_sectors(cfg, lun, start_sector, orig_bytes, sector_size=SECTOR_SIZE)
    readback = fh.read_sectors_bytes(lun, start_sector, num_sectors, sector_size=SECTOR_SIZE)
    rb_sha = _sha256_bytes(readback)
    if rb_sha != orig_sha:
        raise FirehoseError(f"Restore-only readback mismatch: got {rb_sha}, expected {orig_sha}")
    gpt_after = read_and_verify_both_gpts(fh, EXPECTED_TOTAL_BLOCKS, tag="restore_only_post")
    return {
        "mode": "restore-only",
        "restore": restore_res,
        "readback_sha256": rb_sha,
        "gpt_post": gpt_after,
    }


def _connect_and_init(args) -> tuple[PyUSBTransport, BoundedFirehoseWriter, FirehoseConfig]:
    loader_sha = args.expected_sha256.lower()
    if loader_sha != EXPECTED_LOADER_SHA256:
        raise FirehoseError(
            f"Unexpected --expected-sha256 {loader_sha}; only verified {EXPECTED_LOADER_SHA256} is allowed"
        )
    loader_bytes = verify_loader_sha256(args.loader, loader_sha)
    tr = PyUSBTransport(vid=SAHARA_VID, pid=SAHARA_PID)
    fh = BoundedFirehoseWriter(tr)
    if not args.skip_sahara:
        sahara_status = sahara_upload_programmer(tr, loader_bytes)
        if sahara_status.startswith("already_firehose:"):
            initial_xml = sahara_status.split(":", 1)[1].encode("utf-8", errors="replace")
            fh._rx_buf.extend(initial_xml)
    fh.drain_initial()
    fh.nop()
    cfg = fh.configure(memory_name="eMMC")
    return tr, fh, cfg


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--loader", type=Path, required=True)
    parser.add_argument("--expected-sha256", required=True)
    parser.add_argument("--skip-sahara", action="store_true")
    parser.add_argument("--show-serial", action="store_true")

    subs = parser.add_subparsers(dest="cmd", required=True)

    pre = subs.add_parser("preflight", help="Read-only check of geometry, both GPTs, full rawdump, and target/guard sectors")
    pre.add_argument("--guard-sectors", type=int, default=DEFAULT_GUARD_SECTORS)
    pre.add_argument("--skip-full-rawdump", action="store_true", help="Skip 128 MiB rawdump read during quick preflight")

    wt = subs.add_parser("write-test", help="Backup rawdump+target+neighbors, write pattern, verify only 4096 B changed, check both GPTs")
    wt.add_argument("--work-dir", type=Path, required=True)
    wt.add_argument("--confirm-range", required=True, help="Must be 0:10354688:8")
    wt.add_argument("--guard-sectors", type=int, default=DEFAULT_GUARD_SECTORS)

    vr = subs.add_parser("verify-and-restore", help="After reconnect: verify pattern, restore original, verify byte-exact rawdump & both GPTs")
    vr.add_argument("--work-dir", type=Path, required=True)
    vr.add_argument("--confirm-range", required=True, help="Must be 0:10354688:8")

    vpr = subs.add_parser("verify-post-restore", help="After 2nd EDL restart: verify restored rawdump SHA-256, byte-exact match & both GPTs")
    vpr.add_argument("--work-dir", type=Path, required=True)
    vpr.add_argument("--confirm-range", required=True, help="Must be 0:10354688:8")

    ro = subs.add_parser("restore-only", help="Restore target window from a raw backup binary and verify")
    ro.add_argument("--backup", type=Path, required=True)
    ro.add_argument("--confirm-range", required=True, help="Must be 0:10354688:8")
    ro.add_argument("--guard-sectors", type=int, default=DEFAULT_GUARD_SECTORS)

    pwr = subs.add_parser("power-reset", help="Send <power value='reset'|'off'|'edl'/> cleanly")
    pwr.add_argument("--mode", default="reset", choices=["reset", "off", "edl"])

    args = parser.parse_args()
    tr: PyUSBTransport | None = None
    try:
        if args.cmd in ("write-test", "verify-and-restore", "verify-post-restore", "restore-only"):
            lun, start, count = parse_confirm_range(args.confirm_range)
        else:
            lun, start, count = ALLOWED_LUN, ALLOWED_START_MIN, ALLOWED_COUNT

        tr, fh, cfg = _connect_and_init(args)
        if args.cmd == "preflight":
            out = run_preflight(
                fh,
                lun,
                start,
                count,
                args.guard_sectors,
                show_serial=args.show_serial,
                read_full_rawdump=not args.skip_full_rawdump,
            )
        elif args.cmd == "write-test":
            out = run_write_test(
                fh, cfg, args.work_dir, lun, start, count, args.guard_sectors, show_serial=args.show_serial
            )
        elif args.cmd == "verify-and-restore":
            out = run_verify_and_restore(
                fh, cfg, args.work_dir, lun, start, count, show_serial=args.show_serial
            )
        elif args.cmd == "verify-post-restore":
            out = run_verify_post_restore(
                fh, args.work_dir, lun, start, count, show_serial=args.show_serial
            )
        elif args.cmd == "restore-only":
            out = run_restore_only(
                fh, cfg, args.backup, lun, start, count, args.guard_sectors, show_serial=args.show_serial
            )
        else:
            out = {"mode": "power-reset", **fh.power_reset(args.mode)}
        print(json.dumps(out, indent=2))
    except Exception as exc:
        print(f"Firehose write-test failed: {exc}", file=sys.stderr)
        return 1
    finally:
        if tr is not None:
            tr.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
