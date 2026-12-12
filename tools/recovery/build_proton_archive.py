#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 KontikiOS contributors

"""Assemble and verify a private Proton Drive recovery archive (never commit output)."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile


def sha256_file(path: Path) -> tuple[int, str]:
    h = hashlib.sha256()
    size = 0
    with path.open("rb") as f:
        while chunk := f.read(1024 * 1024):
            size += len(chunk)
            h.update(chunk)
    return size, h.hexdigest()


def link_or_copy(src: Path, dst: Path, *, allow_hardlink: bool = True) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists():
        dst.unlink()
    if allow_hardlink:
        try:
            os.link(src, dst)
            return
        except OSError:
            pass
    shutil.copy2(src, dst)


def build_archive_tree(
    *,
    repo_root: Path,
    full_dump_dir: Path,
    small_backup_dir: Path,
    boot0_path: Path | None,
    boot1_path: Path | None,
    loader_path: Path,
    ota_upx_path: Path | None,
    stage_dir: Path,
    tar_out: Path | None = None,
) -> dict:
    if stage_dir.exists():
        raise FileExistsError(f"Stage directory already exists: {stage_dir}")
    stage_dir.mkdir(mode=0o700, parents=True, exist_ok=True)

    # 1. Full eMMC user-area dump + GPTs + manifest
    for fname in ("mmcblk0_user_area.raw", "gpt_main0.bin", "gpt_backup0.bin", "manifest.json"):
        src = full_dump_dir / fname
        if not src.is_file():
            raise FileNotFoundError(f"Missing required full dump file: {src}")
        link_or_copy(src, stage_dir / "dump" / fname)

    # 2. Separate critical/small partitions
    for fname in ("boot.img", "recovery.img", "vbmeta.img", "manifest.json"):
        src = small_backup_dir / fname
        if not src.is_file():
            raise FileNotFoundError(f"Missing small partition file: {src}")
        out_name = "small_manifest.json" if fname == "manifest.json" else fname
        link_or_copy(src, stage_dir / "partitions" / out_name)
    if boot0_path and boot0_path.is_file():
        link_or_copy(boot0_path, stage_dir / "partitions" / "boot0.bin")
    if boot1_path and boot1_path.is_file():
        link_or_copy(boot1_path, stage_dir / "partitions" / "boot1.bin")

    # 3. Working Firehose loader
    if not loader_path.is_file():
        raise FileNotFoundError(f"Missing Firehose loader: {loader_path}")
    link_or_copy(loader_path, stage_dir / "loader" / loader_path.name)

    # 4. Official OTA package (optional if already downloaded)
    if ota_upx_path and ota_upx_path.is_file():
        link_or_copy(ota_upx_path, stage_dir / "ota" / ota_upx_path.name)

    # 5. Exact recovery tools and documentation snapshot
    tools_src = repo_root / "tools" / "recovery"
    for py in sorted(tools_src.glob("*.py")):
        link_or_copy(py, stage_dir / "tools" / "recovery" / py.name, allow_hardlink=False)

    for doc_rel in (
        Path("EDL_RECOVERY_REPORT.md"),
        Path("docs/reverse-engineering/edl-hardware-entry.md"),
    ):
        src = repo_root / doc_rel
        if src.is_file():
            link_or_copy(src, stage_dir / "docs" / doc_rel.name, allow_hardlink=False)

    en_docs = repo_root / "docs" / "edl-recovery"
    if en_docs.is_dir():
        for md in sorted(en_docs.glob("*.md")):
            link_or_copy(md, stage_dir / "docs" / "edl-recovery" / md.name, allow_hardlink=False)

    # Record git revision if available
    git_rev = "unknown"
    git_branch = "unknown"
    try:
        git_rev = subprocess.check_output(
            ["git", "-C", str(repo_root), "rev-parse", "HEAD"], text=True, stderr=subprocess.DEVNULL
        ).strip()
        git_branch = subprocess.check_output(
            ["git", "-C", str(repo_root), "rev-parse", "--abbrev-ref", "HEAD"], text=True, stderr=subprocess.DEVNULL
        ).strip()
    except Exception:
        pass

    # Compute SHA256SUMS + ARCHIVE_MANIFEST.json
    entries = []
    sha_lines = []
    for path in sorted(p for p in stage_dir.rglob("*") if p.is_file()):
        rel = path.relative_to(stage_dir).as_posix()
        sz, digest = sha256_file(path)
        entries.append({"path": rel, "bytes": sz, "sha256": digest})
        sha_lines.append(f"{digest}  {rel}")

    (stage_dir / "SHA256SUMS").write_text("\n".join(sha_lines) + "\n")
    manifest = {
        "schema": "konos-proton-archive-v1",
        "created_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "classification": "PRIVATE + LICENSE_RESTRICTED (DO NOT UPLOAD TO PUBLIC GIT)",
        "git_branch": git_branch,
        "git_commit": git_rev,
        "ota_included": bool(ota_upx_path and ota_upx_path.is_file()),
        "file_count": len(entries),
        "total_bytes": sum(e["bytes"] for e in entries),
        "files": entries,
    }
    (stage_dir / "ARCHIVE_MANIFEST.json").write_text(json.dumps(manifest, indent=2) + "\n")

    tar_info = None
    if tar_out is not None:
        tar_out.parent.mkdir(parents=True, exist_ok=True)
        tmp_tar = tar_out.with_suffix(tar_out.suffix + ".tmp")
        with tarfile.open(tmp_tar, "w") as tf:
            tf.add(stage_dir, arcname=stage_dir.name)
        os.replace(tmp_tar, tar_out)
        tsz, tsha = sha256_file(tar_out)
        tar_info = {"tar_path": str(tar_out), "bytes": tsz, "sha256": tsha}
        tar_out.with_suffix(tar_out.suffix + ".sha256").write_text(f"{tsha}  {tar_out.name}\n")

    return {"stage_dir": str(stage_dir), "manifest": manifest, "tar": tar_info}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-root", type=Path, default=Path("."))
    parser.add_argument("--full-dump-dir", type=Path, required=True)
    parser.add_argument("--small-backup-dir", type=Path, required=True)
    parser.add_argument("--boot0", type=Path, default=None)
    parser.add_argument("--boot1", type=Path, default=None)
    parser.add_argument("--loader", type=Path, required=True)
    parser.add_argument("--ota-upx", type=Path, default=None)
    parser.add_argument("--stage-dir", type=Path, required=True)
    parser.add_argument("--tar-out", type=Path, default=None)
    args = parser.parse_args()

    try:
        res = build_archive_tree(
            repo_root=args.repo_root,
            full_dump_dir=args.full_dump_dir,
            small_backup_dir=args.small_backup_dir,
            boot0_path=args.boot0,
            boot1_path=args.boot1,
            loader_path=args.loader,
            ota_upx_path=args.ota_upx,
            stage_dir=args.stage_dir,
            tar_out=args.tar_out,
        )
        print(json.dumps({
            "stage_dir": res["stage_dir"],
            "file_count": res["manifest"]["file_count"],
            "total_bytes": res["manifest"]["total_bytes"],
            "ota_included": res["manifest"]["ota_included"],
            "tar": res["tar"],
        }, indent=2))
        return 0
    except Exception as exc:
        print(f"Archive build failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
