#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 KontikiOS contributors

"""Verify local Kon-Tiki 2 GPT slices and independently read boot-chain copies."""

import argparse
import hashlib
from pathlib import Path
import struct
import zlib


SECTOR = 512
PARTITIONS = {"boot": (262144, 131072), "recovery": (393216, 131072),
              "vbmeta": (10485760, 128)}


def read_gpt(path, start, end, header_lba, peer_lba, total):
    with path.open("rb") as f:
        if f.seek(0, 2) != (end - start) * SECTOR:
            raise ValueError("unexpected GPT slice length")
        f.seek((header_lba - start) * SECTOR)
        header = bytearray(f.read(SECTOR))
        magic, revision, size, crc, reserved, here, peer, first, last, guid, table, count, stride, table_crc = (
            struct.unpack_from("<8s4I4Q16sQ3I", header)
        )
        if (magic != b"EFI PART" or revision != 0x10000 or not 92 <= size <= SECTOR or
                reserved or here != header_lba or peer != peer_lba or not 1 < first <= last < total - 1 or
                guid == bytes(16)):
            raise ValueError("invalid GPT header or geometry")
        header[16:20] = bytes(4)
        if zlib.crc32(header[:size]) != crc:
            raise ValueError("GPT header CRC mismatch")
        table_end = table + (count * stride + SECTOR - 1) // SECTOR
        if (not count or stride < 128 or stride % 128 or not start <= table < table_end <= end or
                not (here < table < table_end <= first if here == 1 else last < table < table_end <= here)):
            raise ValueError("GPT entry array outside the slice or in usable space")
        f.seek((table - start) * SECTOR)
        entries = f.read(count * stride)
        if zlib.crc32(entries) != table_crc:
            raise ValueError("GPT entry array CRC mismatch")
    return first, last, guid, count, stride, entries


def verify_gpt(primary, backup, total):
    # shortcut: fixed 34/33-sector slices; revisit only after confirming a different layout.
    if total < 68:
        raise ValueError("invalid user-area size")
    with primary.open("rb") as f:
        mbr = f.read(SECTOR)
    lba_start, lba_size = struct.unpack_from("<II", mbr, 454)
    if (len(mbr) != SECTOR or mbr[510:] != b"\x55\xaa" or mbr[450] != 0xEE or
            lba_start != 1 or lba_size not in (min(total - 1, 0xFFFFFFFF), 0xFFFFFFFF) or
            any(mbr[462:510])):
        raise ValueError("invalid protective MBR")
    main = read_gpt(primary, 0, 34, 1, total - 1, total)
    other = read_gpt(backup, total - 33, total, total - 1, 1, total)
    if main != other:
        raise ValueError("primary and backup GPT disagree")
    first, last, _, count, stride, entries = main
    partitions, ranges = {}, []
    guids = set()
    for i in range(count):
        ent = entries[i * stride:(i + 1) * stride]
        if ent[:16] == bytes(16):
            continue
        guid = ent[16:32]
        if guid == bytes(16) or guid in guids:
            raise ValueError("missing or duplicate partition GUID")
        guids.add(guid)
        lo, hi = struct.unpack_from("<QQ", ent, 32)
        name = ent[56:128].decode("utf-16-le").split("\0", 1)[0]
        if not first <= lo <= hi <= last or name in partitions:
            raise ValueError("invalid partition bounds or duplicate name")
        partitions[name] = (lo, hi - lo + 1)
        ranges.append((lo, hi))
    ranges.sort()
    if any(a[1] >= b[0] for a, b in zip(ranges, ranges[1:])):
        raise ValueError("overlapping partitions")
    if any(partitions.get(name) != bounds for name, bounds in PARTITIONS.items()):
        raise ValueError("GPT boot-chain layout does not match M0")
    return len(partitions)


def verify_pair(first, second, size):
    if first.samefile(second):
        raise ValueError("expected two independent files, not aliases")
    digests = []
    for path in (first, second):
        with path.open("rb") as f:
            if f.seek(0, 2) != size:
                raise ValueError("unexpected read length")
            f.seek(0)
            fill = f.read(1)
            f.seek(0)
            blank = fill in (b"\x00", b"\xff")
            digest = hashlib.sha256()
            read = 0
            while chunk := f.read(1024**2):
                read += len(chunk)
                if read > size:
                    raise ValueError("unexpected read length")
                digest.update(chunk)
                blank = blank and chunk.count(fill) == len(chunk)
            if read != size:
                raise ValueError("unexpected read length")
            # Matching empty/fill captures cannot establish a usable backup.
            if blank:
                raise ValueError("capture contains only 0x00 or only 0xff")
            digests.append(digest.hexdigest())
    if digests[0] != digests[1]:
        raise ValueError("repeat reads differ")
    return digests[0]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="check", required=True)
    gpt = subs.add_parser("gpt")
    gpt.add_argument("primary", type=Path)
    gpt.add_argument("backup", type=Path)
    gpt.add_argument("sectors", type=int, help="independently observed user-area sector count")
    pair = subs.add_parser("pair")
    pair.add_argument("kind", choices=PARTITIONS)
    pair.add_argument("first", type=Path)
    pair.add_argument("second", type=Path)
    args = parser.parse_args()
    try:
        if args.check == "gpt":
            count = verify_gpt(args.primary, args.backup, args.sectors)
            print(f"Both GPTs agree; CRCs and M0 boot-chain extents valid; {count} partitions")
        else:
            size = PARTITIONS[args.kind][1] * SECTOR
            digest = verify_pair(args.first, args.second, size)
            print(f"{args.kind}: {size} bytes; repeat reads agree; SHA-256={digest}")
    except (OSError, ValueError) as exc:
        parser.exit(1, f"Backup verification failed: {exc}\n")


if __name__ == "__main__":
    main()
