#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 KontikiOS contributors

"""Audit git index, working tree, and commit history for private data or binaries."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import subprocess
import sys


RESTRICTED_EXTENSIONS = {
    ".apk", ".bin", ".dat", ".deb", ".dtb", ".dump", ".elf", ".gz", ".img",
    ".jar", ".key", ".mbn", ".odex", ".p12", ".pem", ".raw", ".so", ".tar",
    ".upx", ".vdex", ".wbf", ".xz", ".zip", ".zst",
}

SENSITIVE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("private_key_header", re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----")),
    ("unredacted_serial_json", re.compile(r'"(?:serial_hex|serial_num)"\s*:\s*"(?!REDACTED)[^"]+"')),
    ("mac_address_colon", re.compile(r"\b(?:[0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}\b")),
    ("auth_token_bearer", re.compile(r"(?i)(?:ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|AIza[0-9A-Za-z\-_]{30,})")),
)


def scan_text(text: str, rel_path: str) -> list[dict[str, str]]:
    findings: list[dict[str, str]] = []
    for name, pat in SENSITIVE_PATTERNS:
        for m in pat.finditer(text):
            # Allow known X.509 SHA-256 certificate fingerprints (32 bytes = 32 colon pairs, not 6)
            if name == "mac_address_colon":
                line_start = text.rfind("\n", 0, m.start()) + 1
                line_end = text.find("\n", m.end())
                line = text[line_start : len(text) if line_end == -1 else line_end]
                if "Fingerprint=" in line or re.search(r"(?:[0-9a-fA-F]{2}:){15,}", line):
                    continue
            findings.append({"path": rel_path, "rule": name, "match": m.group(0)[:64]})
    return findings


def audit_paths(root: Path, rel_paths: list[str]) -> list[dict[str, str]]:
    findings: list[dict[str, str]] = []
    for rel in rel_paths:
        p = root / rel
        if p.suffix.lower() in RESTRICTED_EXTENSIONS:
            findings.append({"path": rel, "rule": "restricted_extension", "match": p.suffix})
            continue
        if not p.is_file():
            continue
        raw = p.read_bytes()
        if b"\x00" in raw[:4096]:
            findings.append({"path": rel, "rule": "binary_nul_bytes", "match": "NUL"})
            continue
        text = raw.decode("utf-8", errors="replace")
        findings.extend(scan_text(text, rel))
    return findings


def git_tracked_files(repo: Path) -> list[str]:
    out = subprocess.check_output(["git", "-C", str(repo), "ls-files"], text=True)
    return [line for line in out.splitlines() if line]


def audit_git_history(repo: Path) -> list[dict[str, str]]:
    out = subprocess.check_output(
        ["git", "-C", str(repo), "log", "--all", "--name-only", "--pretty=format:"],
        text=True,
    )
    findings: list[dict[str, str]] = []
    seen = set()
    for line in out.splitlines():
        rel = line.strip()
        if not rel or rel in seen:
            continue
        seen.add(rel)
        if Path(rel).suffix.lower() in RESTRICTED_EXTENSIONS:
            findings.append({"path": rel, "rule": "history_restricted_extension", "match": Path(rel).suffix})
    return findings


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path("."))
    parser.add_argument("--include-untracked", action="store_true", help="Also scan untracked non-ignored files")
    parser.add_argument("--check-history", action="store_true", help="Check all historical committed filenames")
    args = parser.parse_args()

    paths = git_tracked_files(args.repo)
    if args.include_untracked:
        extra = subprocess.check_output(
            ["git", "-C", str(args.repo), "ls-files", "--others", "--exclude-standard"],
            text=True,
        )
        paths = sorted(set(paths) | {l for l in extra.splitlines() if l})

    findings = audit_paths(args.repo, paths)
    if args.check_history:
        findings.extend(audit_git_history(args.repo))

    result = {"scanned_files": len(paths), "findings": findings}
    print(json.dumps(result, indent=2))
    return 1 if findings else 0


if __name__ == "__main__":
    raise SystemExit(main())
