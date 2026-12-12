# Read-Only Backup Procedure & Integrity Verification

All backup utilities (`firehose_ro.py`, `edl_backup.py`) in `tools/recovery/` are **strictly read-only by construction**: they contain no XML builders for `<program>`, `<erase>`, `<patch>`, `<firmwarewrite>`, `<setbootablestoragedrive>`, `<poke>`, or arbitrary raw XML, require `--expected-sha256` on the Firehose binary, and explicitly block `LUN 3` (`RPMB`). Bounded 4 KiB write/restore validation lives separately in `tools/recovery/firehose_wr_test.py`.

## 1. Pre-Flight Checklist

1. **Free disk space check:**
   - Full eMMC user-area dump (`full-user-area`): `31,268,536,320` B (`~29.12 GiB`) + GPT slices + `2 GiB` margin = **minimum `35 GiB` free** for a single copy (**`70 GiB`** for independent double-read).
   - Non-user partitions (`critical` profile — 44 partitions excluding `system`, `vendor`, `cache`, `userdata`, `rawdump`): `~491 MiB` (`514,739,712` B) + `2 GiB` margin.
   - `edl_backup.py` checks `shutil.disk_usage()` automatically and aborts if space is insufficient.
2. **Host USB permissions:** Verify `05c6:9008` is accessible to the `adbusers` group (`MODE="0660"`), without world-writable (`0666`) rules.
3. **Verify programmer locally or fetch from pinned origin:**
   ```sh
   python3 tools/recovery/fetch_artifacts.py --out-dir artifacts/external
   ```

## 2. Step-by-Step Read-Only Procedure

### Step A — Sahara-only Identification (No Programmer Upload)
```sh
timeout -k 1s 5s adb -d reboot edl
sleep 3
uv run --no-project --with pyusb python3 tools/recovery/sahara_id.py --json
```
Confirm `hwid_hex == "0x000cc0e100000000"` (`SDM636`) and `pk_hash_hex == "0x7be49b72f9e4337223ccb84d6eccca4e61ce16e3602ac2008cb18b75babe6d09"`. (By default `serial_hex` is output as `"REDACTED"`.)

### Step B — Plan & Check Disk Space
```sh
LOADER=artifacts/external/000cc0e100000000_7be49b72f9e43372_fhprg_bqx2_peek.bin
SHA=b3e409558677f9b280fed7851e8cc66f0079ad78ef0b07519a3a98d86c14d41b
OUT=/path/to/private-backup

uv run --no-project --with pyusb python3 tools/recovery/firehose_ro.py \
  --loader "$LOADER" --expected-sha256 "$SHA" \
  read-gpt --out-dir "$OUT" --total-sectors 61071360

python3 tools/recovery/edl_backup.py plan \
  --gpt-main "$OUT/gpt_main0.bin" --profile full-user-area --out-dir "$OUT"
```

### Step C — Execute Backup with Resume Support
```sh
uv run --no-project --with pyusb python3 tools/recovery/edl_backup.py run \
  --loader "$LOADER" --expected-sha256 "$SHA" \
  --profile full-user-area --chunk-sectors 16384 --resume --out-dir "$OUT"
```
- **Profiles:** `small-safe` (`boot`, `recovery`, `vbmeta` + GPTs), `critical` (44 firmware/boot partitions + GPTs, no `userdata`), `full-user-area` (full LUN 0 + GPTs).
- **USB error recovery (`--resume` & post-Sahara quirk):** Progress is checkpointed atomically to `*.state.json.tmp` → `*.state.json` after each completed chunk. If USB drops mid-chunk, re-running with `--resume` truncates the partial output file back to `done_sectors * 512` bytes and resumes cleanly from the exact sector boundary. If the very first `<nop />` immediately after `SAHARA_DONE_RSP` times out (`[Errno 110]`), wait ~2 s and re-run with `--skip-sahara` (Firehose is already resident in RAM).

### Step D — Optional Read of Hardware `boot0` / `boot1` (LUN 1 / LUN 2)
`VERIFIED_DEVICE`: Both `boot0` (`LUN 1`) and `boot1` (`LUN 2`) are `8,192` sectors (`4,194,304` B) and are 100% `0x00` on this unit. They can be read safely without changing eMMC `EXT_CSD`:
```sh
uv run --no-project --with pyusb python3 tools/recovery/firehose_ro.py \
  --loader "$LOADER" --expected-sha256 "$SHA" \
  read-sectors --lun 1 --start 0 --count 8192 --out "$OUT/boot0.bin"
```
`LUN 3` (`RPMB`, 4 MiB) is excluded and explicitly refused in `firehose_ro.py`.

### Step E — Clean Exit to Android
```sh
uv run --no-project --with pyusb python3 - <<'EOF'
import sys; sys.path.insert(0, "tools/recovery")
from sahara_id import PyUSBTransport
tr = PyUSBTransport()
tr.write(b'<?xml version="1.0" ?><data><power value="reset"/></data>')
print(tr.read(4096, 2000).decode(errors="replace"))
tr.close()
EOF
```

## 3. Backup Integrity Verification

`OUT` is the full user-area backup. Set `SMALL_SAFE_DIR` to the separate, independently acquired `small-safe` backup before cross-checking. If it is unavailable, omit `--reference-dir` and report the independent comparison as **not performed**.

1. **Manifest, sizes, SHA-256, GPT CRC & cross-reference verification:**
   ```sh
   python3 tools/recovery/edl_backup.py verify \
     --backup-dir "$OUT" --reference-dir "$SMALL_SAFE_DIR"
   ```
   This verifies:
   - Exact byte lengths and SHA-256 digests of every file in `manifest.json`.
   - Primary & backup GPT header CRC-32, entry array CRC-32, primary==backup equality, unique non-zero partition GUIDs, non-overlapping bounds, and match with M0 boot-chain extents (`verify_backup.py`).
   - Exact match between `gpt_main0.bin`/`gpt_backup0.bin` and the first 34 / last 33 sectors of `mmcblk0_user_area.raw`.
   - Slice SHA-256 matches against **available** reference copies. The verifier skips missing files. Require `full_dump_checks.matched_reference_partitions` to list **all three** of `boot`, `recovery` and `vbmeta` before claiming the full independent comparison, even if the command exits successfully.
2. **Structural verification (never rely on hash equality alone):**
   - With `hw-discovery` cloned alongside `edl-discovery`, run `python3 ../hw-discovery/tools/root/inspect_image.py "$SMALL_SAFE_DIR/boot.img"` and repeat for `"$SMALL_SAFE_DIR/recovery.img"`. Both should report Android header v0, `page_bytes=4096` and `kernel_bytes=12965103`. Expect `ramdisk_bytes=0` for boot and `6277699` (gzip) for recovery. The full dump directory alone does not provide these separate images.
   - Confirm `boot[:12973352]` and `recovery[:19252524]` match OTA `boot.img` (`bfb6f6e5...`) and OTA-reconstructed `stock-recovery.img` (`151fbe43...`) byte-for-byte, with zero-filled tails.
- **Observed full-dump check (`VERIFIED_DEVICE`):** Full `mmcblk0_user_area.raw` (`31,268,536,320` B) completed in `22m31s` (`edl_backup.py verify --reference-dir` completed in `39.7s`), matching `gpt_main0.bin`/`gpt_backup0.bin` (48 partitions), `boot`/`recovery`/`vbmeta` slices, and valid `ext4` superblocks (`0xef53`) at `system` (`774,155` × 4 KiB blocks) and `vendor` (`201,594` × 4 KiB blocks).

## 4. Private Archive for Long-Term Storage (Proton Drive)

> [!WARNING]
> This is a private device backup, **not** the [public Firehose mirror](sources-and-checksums.md#public-firehose-mirror). Never enable public link sharing for the archive or its folder. Use a new, nonexistent `--stage-dir`: the current builder deletes an existing staging directory recursively before checking its inputs.

Use `tools/recovery/build_proton_archive.py` to assemble a self-contained private staging directory and uncompressed `.tar` + `.sha256` inside gitignored `artifacts/private_archive/`, including:
- Full `mmcblk0_user_area.raw`, `gpt_main0.bin`, `gpt_backup0.bin`, `manifest.json`
- Separate `boot.img`, `recovery.img`, `vbmeta.img`, `boot0.bin`, `boot1.bin`
- Official OTA `update.upx` (fetched & verified via `fetch_artifacts.py --include-ota`)
- Working Firehose programmer (`000cc0e100000000_7be49b72f9e43372_fhprg_bqx2_peek.bin`)
- Exact snapshot of `tools/recovery/*.py` and documentation (`EDL_RECOVERY_REPORT.md`, `docs/edl-recovery/*`, `docs/reverse-engineering/edl-hardware-entry.md`)
- Complete `ARCHIVE_MANIFEST.json` and `SHA256SUMS`.

Before uploading to cloud storage, verify `sha256sum -c SHA256SUMS` inside the archive (and optionally wrap with `gpg --symmetric --cipher-algo AES256`). **Never commit or upload this archive to GitHub.**
