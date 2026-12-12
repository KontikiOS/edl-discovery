#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 KontikiOS contributors

"""Rebuild the offline Kon-Tiki 2 system ext4 from full OTA v4 transfer data."""

import argparse
from pathlib import Path
import os


BLOCK = 4096
SYSTEM_BLOCKS = 3 * 1024**3 // BLOCK


def ranges(text):
    n, *ends = map(int, text.split(","))
    if not n or n != len(ends) or n % 2:
        raise ValueError("bad range count")
    for lo, hi in zip(ends[::2], ends[1::2]):
        if not 0 <= lo < hi <= SYSTEM_BLOCKS:
            raise ValueError("range outside system image")
        yield lo, hi


def transfers(lines):
    if len(lines) < 5 or lines[0] != "4" or lines[2:4] != ["0", "0"]:
        raise ValueError("expected a full v4 transfer list without stash")
    ops = []
    for line in lines[4:]:
        op, text = line.split()
        if op not in {"new", "zero", "erase"}:
            raise ValueError(f"unsupported transfer: {op}")
        ops.extend((op, lo, hi) for lo, hi in ranges(text))
    ordered = sorted((lo, hi) for _, lo, hi in ops)
    if any(a[1] > b[0] for a, b in zip(ordered, ordered[1:])):
        raise ValueError("overlapping transfer ranges")
    if int(lines[1]) != sum(hi - lo for op, lo, hi in ops if op != "erase"):
        raise ValueError("wrong total block count")
    return ops


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("transfer_list", type=Path)
    parser.add_argument("new_dat", type=Path, help="already decompressed .dat")
    parser.add_argument("output", type=Path, help="new host sparse file, not a block device")
    args = parser.parse_args()
    try:
        ops = transfers(args.transfer_list.read_text().splitlines())
        with args.new_dat.open("rb") as src:
            if src.seek(0, 2) != BLOCK * sum(hi - lo for op, lo, hi in ops if op == "new"):
                raise ValueError("new.dat length does not match the transfer list")
            src.seek(0)
            fd = os.open(args.output, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            try:
                with os.fdopen(fd, "wb") as dst:
                    dst.truncate(SYSTEM_BLOCKS * BLOCK)
                    for op, lo, hi in ops:
                        if op != "new":
                            continue  # shortcut: zero/erase are holes only in a fresh offline image.
                        dst.seek(lo * BLOCK)
                        left = (hi - lo) * BLOCK
                        while left:
                            data = src.read(min(left, 4 * 1024**2))
                            if not data:
                                raise ValueError("new.dat truncated during read")
                            dst.write(data)
                            left -= len(data)
            except BaseException:
                args.output.unlink()
                raise
    except (OSError, ValueError) as exc:
        parser.exit(1, f"System reconstruction failed: {exc}\n")


if __name__ == "__main__":
    main()
