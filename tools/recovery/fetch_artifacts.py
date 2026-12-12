#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 KontikiOS contributors

"""Fetch and cryptographically verify third-party EDL recovery artifacts."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import sys
import urllib.request


@dataclass(frozen=True)
class ArtifactSpec:
    key: str
    filename: str
    url: str
    version: str
    expected_bytes: int
    expected_sha256: str
    expected_md5: str | None
    classification: str
    license_status: str
    notes: str
    optional: bool = False


ARTIFACTS: tuple[ArtifactSpec, ...] = (
    ArtifactSpec(
        key="firehose_bqx2_peek",
        filename="000cc0e100000000_7be49b72f9e43372_fhprg_bqx2_peek.bin",
        url=(
            "https://github.com/bkerler/Loaders/raw/"
            "d204545de8cda512653ae286b73a364d1a4d0574/"
            "qualcomm/factory/sdm636/"
            "000cc0e100000000_7be49b72f9e43372_fhprg_bqx2_peek.bin"
        ),
        version="Feb 4 2018 @ 00:51:33 (bkerler/Loaders commit d204545, blob 6461308)",
        expected_bytes=634384,
        expected_sha256="b3e409558677f9b280fed7851e8cc66f0079ad78ef0b07519a3a98d86c14d41b",
        expected_md5="0f159e0b43ad95974e4ce507ee362aec",
        classification="LICENSE_RESTRICTED",
        license_status="Proprietary Qualcomm/Wingtech test-signed programmer (no OSI license; fetch only, do not redistribute in Git)",
        notes="Read-only verified on Kon-Tiki 2 SDM636 eMMC; byte-identical to fhprg_asus_peek.bin.",
    ),
    ArtifactSpec(
        key="issue125_logs_xml",
        filename="edl_log_xml.zip",
        url="https://github.com/bkerler/edl/files/6978698/edl_log_xml.zip",
        version="2021-08-12 attachment in bkerler/edl#125",
        expected_bytes=4703,
        expected_sha256="962117f44d1e0292e28ed9f5b8d795a2f032ae9f755c1d7e44d75145fdcd85dc",
        expected_md5=None,
        classification="PUBLIC",
        license_status="Public GitHub issue attachment by mergen3107 (edl_1.txt, edl_2.txt, rawprogram0.xml)",
        notes="Historical Kon-Tiki 2 EDL log and rawprogram0.xml matching all 48 live GPT partitions.",
    ),
    ArtifactSpec(
        key="onyx_kontiki2_ota",
        filename="update.upx",
        url="https://onyx-boox.ru/files/kontiki2/update.upx",
        version='3.3.2-mc build 13752 (HTTP ETag "6728a2b9-73399059")',
        expected_bytes=1933152345,
        expected_sha256="c2216ff75e87e0534dfb160074b048c3a11d14f1a5a35aa78b087dd284769fe0",
        expected_md5=None,
        classification="LICENSE_RESTRICTED",
        license_status="Proprietary OEM encrypted firmware package by ONYX (do not redistribute)",
        notes="Full 1.93 GB encrypted UPX archive; only fetched when --include-ota is passed.",
        optional=True,
    ),
)


def hash_file(path: Path) -> tuple[int, str, str]:
    sha = hashlib.sha256()
    md5 = hashlib.md5()
    size = 0
    with path.open("rb") as f:
        while chunk := f.read(1024 * 1024):
            size += len(chunk)
            sha.update(chunk)
            md5.update(chunk)
    return size, sha.hexdigest(), md5.hexdigest()


def verify_artifact_file(path: Path, spec: ArtifactSpec) -> dict[str, str | int]:
    size, sha, md5 = hash_file(path)
    if size != spec.expected_bytes:
        raise ValueError(f"{spec.filename}: size {size} != expected {spec.expected_bytes}")
    if sha != spec.expected_sha256.lower():
        raise ValueError(f"{spec.filename}: SHA-256 {sha} != expected {spec.expected_sha256}")
    if spec.expected_md5 and md5 != spec.expected_md5.lower():
        raise ValueError(f"{spec.filename}: MD5 {md5} != expected {spec.expected_md5}")
    return {"file": str(path), "bytes": size, "sha256": sha, "md5": md5, "status": "verified"}


def fetch_artifact(spec: ArtifactSpec, out_dir: Path, *, opener=urllib.request.urlopen) -> dict[str, str | int]:
    out_dir.mkdir(parents=True, exist_ok=True)
    dest = out_dir / spec.filename
    if dest.is_file():
        try:
            res = verify_artifact_file(dest, spec)
            res["status"] = "cached_verified"
            return res
        except ValueError:
            pass

    tmp = out_dir / (spec.filename + ".part")
    req = urllib.request.Request(spec.url, headers={"User-Agent": "KonOS-EDL-Fetcher/1.0"})
    with opener(req, timeout=60) as resp, tmp.open("wb") as wf:
        while chunk := resp.read(1024 * 1024):
            wf.write(chunk)
    try:
        res = verify_artifact_file(tmp, spec)
    except Exception:
        tmp.unlink(missing_ok=True)
        raise
    os.replace(tmp, dest)
    res["file"] = str(dest)
    return res


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, default=Path("artifacts/external"))
    parser.add_argument("--include-ota", action="store_true", help="Also fetch 1.93 GB update.upx")
    parser.add_argument("--list", action="store_true", help="List known artifacts and checksums without downloading")
    args = parser.parse_args()

    if args.list:
        print(json.dumps([vars(a) for a in ARTIFACTS], indent=2))
        return 0

    results = []
    try:
        for spec in ARTIFACTS:
            if spec.optional and not args.include_ota:
                continue
            results.append(fetch_artifact(spec, args.out_dir))
    except Exception as exc:
        print(f"Artifact fetch failed: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(results, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
