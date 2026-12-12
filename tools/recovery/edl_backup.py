#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 KontikiOS contributors

"""Read-only EDL backup planner, runner (with resume), and manifest verifier."""

from __future__ import annotations

import argparse
from dataclasses import asdict
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import sys
import tempfile
from typing import Any

from firehose_ro import (
    DEFAULT_CHUNK_SECTORS,
    FirehoseClient,
    FirehoseError,
    SECTOR_SIZE,
    _connect_and_init,
    read_range_with_resume,
)
from verify_backup import verify_gpt


SMALL_SAFE_PARTITIONS = ("boot", "recovery", "vbmeta")
# Non-user partitions useful for emergency recovery (excludes large/personal userdata, system, vendor, cache, rawdump).
CRITICAL_EXCLUDE = {"system", "vendor", "cache", "userdata", "rawdump"}
MIN_EXTRA_MARGIN_BYTES = 2 * 1024**3  # 2 GiB safety headroom


def parse_gpt_entries(primary_gpt_bytes: bytes) -> tuple[int, list[dict[str, Any]]]:
    if len(primary_gpt_bytes) < 1024:
        raise ValueError("Primary GPT slice too short")
    hdr = primary_gpt_bytes[512:1024]
    magic, _, _, _, _, _, _, _, last_usable, _, tbl_lba, count, stride, _ = struct.unpack_from(
        "<8s4I4Q16sQ3I", hdr
    )
    if magic != b"EFI PART":
        raise ValueError("Invalid EFI PART header")
    start_off = tbl_lba * SECTOR_SIZE
    entries_bytes = primary_gpt_bytes[start_off : start_off + count * stride]
    partitions: list[dict[str, Any]] = []
    for i in range(count):
        ent = entries_bytes[i * stride : (i + 1) * stride]
        if len(ent) < 128 or ent[:16] == bytes(16):
            continue
        lo, hi = struct.unpack_from("<QQ", ent, 32)
        name = ent[56:128].decode("utf-16-le").split("\0", 1)[0]
        partitions.append({
            "name": name,
            "lun": 0,
            "start_sector": lo,
            "num_sectors": hi - lo + 1,
            "bytes": (hi - lo + 1) * SECTOR_SIZE,
        })
    return last_usable + 34, partitions


def select_targets(
    profile: str,
    total_sectors: int,
    partitions: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    targets: list[dict[str, Any]] = [
        {"name": "gpt_main0", "lun": 0, "start_sector": 0, "num_sectors": 34, "bytes": 34 * SECTOR_SIZE, "file": "gpt_main0.bin"},
        {"name": "gpt_backup0", "lun": 0, "start_sector": total_sectors - 33, "num_sectors": 33, "bytes": 33 * SECTOR_SIZE, "file": "gpt_backup0.bin"},
    ]
    if profile == "small-safe":
        wanted = set(SMALL_SAFE_PARTITIONS)
        for p in partitions:
            if p["name"] in wanted:
                targets.append({**p, "file": f"{p['name']}.img"})
    elif profile == "critical":
        for p in partitions:
            if p["name"] not in CRITICAL_EXCLUDE:
                targets.append({**p, "file": f"{p['name']}.img"})
    elif profile == "full-user-area":
        targets.append({
            "name": "mmcblk0_user_area",
            "lun": 0,
            "start_sector": 0,
            "num_sectors": total_sectors,
            "bytes": total_sectors * SECTOR_SIZE,
            "file": "mmcblk0_user_area.raw",
        })
    else:
        raise ValueError(f"Unknown backup profile: {profile}")
    return targets


def check_free_space(out_dir: Path, required_bytes: int, margin_bytes: int = MIN_EXTRA_MARGIN_BYTES) -> dict[str, int]:
    probe_dir = out_dir
    while not probe_dir.exists() and probe_dir != probe_dir.parent:
        probe_dir = probe_dir.parent
    usage = shutil.disk_usage(probe_dir)
    needed = required_bytes + margin_bytes
    if usage.free < needed:
        raise OSError(
            f"Insufficient free space in {probe_dir}: free={usage.free} B, "
            f"required={required_bytes} B + margin={margin_bytes} B ({needed} B)"
        )
    return {"free_bytes": usage.free, "required_bytes": required_bytes, "margin_bytes": margin_bytes}


def sha256_file(path: Path) -> tuple[int, str]:
    h = hashlib.sha256()
    size = 0
    with path.open("rb") as f:
        while chunk := f.read(1024 * 1024):
            size += len(chunk)
            h.update(chunk)
    return size, h.hexdigest()


def sha256_slice(path: Path, offset: int, size: int) -> str:
    h = hashlib.sha256()
    remaining = size
    with path.open("rb") as f:
        f.seek(offset)
        while remaining > 0:
            chunk = f.read(min(1024 * 1024, remaining))
            if not chunk:
                raise ValueError(f"Unexpected EOF in {path} at offset {offset} (remaining {remaining})")
            h.update(chunk)
            remaining -= len(chunk)
    return h.hexdigest()


def verify_manifest(
    backup_dir: Path,
    manifest_path: Path | None = None,
    reference_dir: Path | None = None,
) -> dict[str, Any]:
    mpath = manifest_path or (backup_dir / "manifest.json")
    manifest = json.loads(mpath.read_text())
    entries = manifest["entries"]
    total_sectors = int(manifest["total_sectors"])
    sector_size = int(manifest.get("sector_size", SECTOR_SIZE))
    verified = 0
    full_raw_path: Path | None = None
    for ent in entries:
        fpath = backup_dir / ent["file"]
        if not fpath.is_file():
            raise FileNotFoundError(f"Missing backup file: {fpath}")
        actual_bytes, actual_sha = sha256_file(fpath)
        if actual_bytes != int(ent["bytes"]):
            raise ValueError(f"Size mismatch for {ent['file']}: {actual_bytes} != {ent['bytes']}")
        if actual_sha.lower() != ent["sha256"].lower():
            raise ValueError(f"SHA-256 mismatch for {ent['file']}: {actual_sha} != {ent['sha256']}")
        if ent["name"] == "mmcblk0_user_area":
            full_raw_path = fpath
        verified += 1

    gpt_main = backup_dir / "gpt_main0.bin"
    gpt_bak = backup_dir / "gpt_backup0.bin"
    gpt_parts = None
    if gpt_main.is_file() and gpt_bak.is_file():
        gpt_parts = verify_gpt(gpt_main, gpt_bak, total_sectors)

    full_dump_checks: dict[str, Any] | None = None
    if full_raw_path is not None:
        expected_total_bytes = total_sectors * sector_size
        if full_raw_path.stat().st_size != expected_total_bytes:
            raise ValueError("Full user-area dump length does not match total_sectors * sector_size")
        with full_raw_path.open("rb") as rawf:
            raw_primary = rawf.read(34 * sector_size)
            rawf.seek((total_sectors - 33) * sector_size)
            raw_backup = rawf.read(33 * sector_size)
        if gpt_main.is_file() and raw_primary != gpt_main.read_bytes():
            raise ValueError("Full dump primary GPT bytes disagree with gpt_main0.bin")
        if gpt_bak.is_file() and raw_backup != gpt_bak.read_bytes():
            raise ValueError("Full dump backup GPT bytes disagree with gpt_backup0.bin")
        with tempfile.TemporaryDirectory() as tmpd:
            tp, tb = Path(tmpd) / "p.bin", Path(tmpd) / "b.bin"
            tp.write_bytes(raw_primary)
            tb.write_bytes(raw_backup)
            raw_gpt_parts = verify_gpt(tp, tb, total_sectors)

        _, gpt_list = parse_gpt_entries(raw_primary)
        part_map = {p["name"]: p for p in gpt_list}
        matched_refs = {}
        if reference_dir is not None:
            for pname, fname in (("boot", "boot.img"), ("recovery", "recovery.img"), ("vbmeta", "vbmeta.img")):
                ref_file = reference_dir / fname
                if ref_file.is_file() and pname in part_map:
                    pinfo = part_map[pname]
                    raw_sha = sha256_slice(full_raw_path, pinfo["start_sector"] * sector_size, pinfo["bytes"])
                    _, ref_sha = sha256_file(ref_file)
                    if raw_sha != ref_sha:
                        raise ValueError(f"Full dump slice {pname} disagrees with reference {ref_file}")
                    matched_refs[pname] = raw_sha
        full_dump_checks = {
            "bytes": expected_total_bytes,
            "gpt_partitions_in_raw": raw_gpt_parts,
            "matched_reference_partitions": sorted(matched_refs),
        }

    return {
        "verified_files": verified,
        "total_sectors": total_sectors,
        "gpt_partitions": gpt_parts,
        "full_dump_checks": full_dump_checks,
    }


def run_backup(args) -> int:
    args.out_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    tr, fh, meta = _connect_and_init(args)
    try:
        info = fh.get_storage_info(lun=0, show_serial=args.show_serial)
        if info.block_size != SECTOR_SIZE:
            raise FirehoseError(f"Unexpected block_size={info.block_size}")
        total_sectors = info.total_blocks
        gpt_main_path = args.out_dir / "gpt_main0.bin"
        gpt_bak_path = args.out_dir / "gpt_backup0.bin"
        read_range_with_resume(fh, 0, 0, 34, gpt_main_path, resume=args.resume)
        read_range_with_resume(fh, 0, total_sectors - 33, 33, gpt_bak_path, resume=args.resume)
        verify_gpt(gpt_main_path, gpt_bak_path, total_sectors)
        _, partitions = parse_gpt_entries(gpt_main_path.read_bytes())
        targets = select_targets(args.profile, total_sectors, partitions)
        required_bytes = sum(t["bytes"] for t in targets)
        space = check_free_space(args.out_dir, required_bytes)

        manifest_entries = []
        for t in targets:
            if t["start_sector"] < 0 or t["num_sectors"] <= 0 or t["start_sector"] + t["num_sectors"] > total_sectors:
                raise ValueError(f"Target {t['name']} out of bounds for total_sectors={total_sectors}")
            out_file = args.out_dir / t["file"]
            if t["name"] in ("gpt_main0", "gpt_backup0") and out_file.exists():
                sz, digest = sha256_file(out_file)
                res = {"bytes": sz, "sha256": digest}
            else:
                res = read_range_with_resume(
                    fh,
                    t["lun"],
                    t["start_sector"],
                    t["num_sectors"],
                    out_file,
                    chunk_sectors=args.chunk_sectors,
                    resume=args.resume,
                    total_sectors=total_sectors,
                )
            manifest_entries.append({
                "name": t["name"],
                "file": t["file"],
                "lun": t["lun"],
                "start_sector": t["start_sector"],
                "num_sectors": t["num_sectors"],
                "bytes": res["bytes"],
                "sha256": res["sha256"],
            })

        manifest = {
            "schema": "konos-edl-backup-v1",
            "created_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "profile": args.profile,
            "loader_sha256": args.expected_sha256.lower(),
            "total_sectors": total_sectors,
            "sector_size": SECTOR_SIZE,
            "storage_info": asdict(info),
            "disk_space_check": space,
            "non_user_area_note": (
                "User area (LUN 0) only. eMMC boot0/boot1 (LUN 1/2) and authenticated "
                "RPMB (LUN 3, 4 MiB) are NOT covered by user-area dumps."
            ),
            "entries": manifest_entries,
        }
        manifest_tmp = args.out_dir / "manifest.json.tmp"
        manifest_tmp.write_text(json.dumps(manifest, indent=2) + "\n")
        os.replace(manifest_tmp, args.out_dir / "manifest.json")
        print(json.dumps({"status": "ok", "entries": len(manifest_entries), "out_dir": str(args.out_dir)}, indent=2))
        return 0
    finally:
        tr.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="cmd", required=True)

    plan = subs.add_parser("plan", help="Plan backup and check free space from a primary GPT file")
    plan.add_argument("--gpt-main", type=Path, required=True)
    plan.add_argument("--profile", choices=("small-safe", "critical", "full-user-area"), required=True)
    plan.add_argument("--out-dir", type=Path, required=True)
    plan.add_argument("--margin-bytes", type=int, default=MIN_EXTRA_MARGIN_BYTES)

    run = subs.add_parser("run", help="Execute read-only EDL backup and write manifest.json")
    run.add_argument("--loader", type=Path, required=True)
    run.add_argument("--expected-sha256", required=True)
    run.add_argument("--skip-sahara", action="store_true")
    run.add_argument("--show-serial", action="store_true")
    run.add_argument("--profile", choices=("small-safe", "critical", "full-user-area"), default="small-safe")
    run.add_argument("--chunk-sectors", type=int, default=DEFAULT_CHUNK_SECTORS)
    run.add_argument("--resume", action="store_true")
    run.add_argument("--out-dir", type=Path, required=True)

    ver = subs.add_parser("verify", help="Verify backup directory against manifest.json")
    ver.add_argument("--backup-dir", type=Path, required=True)
    ver.add_argument("--manifest", type=Path, default=None)
    ver.add_argument("--reference-dir", type=Path, default=None, help="Optional dir with boot.img/recovery.img/vbmeta.img to match inside full dump")

    args = parser.parse_args()
    try:
        if args.cmd == "plan":
            total_sectors, partitions = parse_gpt_entries(args.gpt_main.read_bytes())
            targets = select_targets(args.profile, total_sectors, partitions)
            req = sum(t["bytes"] for t in targets)
            space = check_free_space(args.out_dir, req, margin_bytes=args.margin_bytes)
            print(json.dumps({
                "profile": args.profile,
                "total_sectors": total_sectors,
                "target_count": len(targets),
                "required_bytes": req,
                "disk_space": space,
                "targets": targets,
            }, indent=2))
            return 0
        if args.cmd == "run":
            return run_backup(args)
        if args.cmd == "verify":
            res = verify_manifest(args.backup_dir, args.manifest, reference_dir=args.reference_dir)
            print(json.dumps(res, indent=2))
            return 0
    except Exception as exc:
        print(f"EDL backup failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
