# KontikiOS — `edl-discovery`

Standalone Qualcomm Emergency Download (**EDL / Qualcomm HS-USB QDLoader 9008**, USB `05c6:9008`), **Sahara**, and **Firehose** recovery research, read-only eMMC backup tooling, and bounded write/restore validation for the **ONYX BOOX Kon-Tiki 2** (`Kon_Tiki2`, Snapdragon 636 / **SDM636**, Nova3 board family, Samsung `DX68MB` eMMC, stock `3.3.2-mc` build `13752`).

---

## Looking for `QC_SDM636.bin`?

In August 2021, user `mergen3107` reported successfully talking to Firehose on an ONYX BOOX Kon-Tiki 2 in [`bkerler/edl#125`](https://github.com/bkerler/edl/issues/125) and MobileRead thread [`t=341084`](https://www.mobileread.com/forums/showthread.php?t=341084) using a file named **`QC_SDM636.bin`**.

- **Original file status:** The exact `QC_SDM636.bin` binary used by `mergen3107` has **never been recovered or hash-compared** (the attached logs in `edl_log_xml.zip` omit the file length, MD5, and SHA-256). **We do not claim binary equivalence.**
- **Experimentally verified working alternative (`VERIFIED_DEVICE`):**
  - Filename (`bkerler/Loaders`): `000cc0e100000000_7be49b72f9e43372_fhprg_bqx2_peek.bin`
  - Byte-identical alias (`bkerler/Loaders`): `qualcomm/factory/sdm630/000ac0e100000000_7be49b72f9e43372_fhprg_asus_peek.bin` (same Git blob `6461308d3c49f77dd87e9b0d628315b4b6203677`)
  - Size: **`634,384` bytes**
  - MD5: **`0f159e0b43ad95974e4ce507ee362aec`** (matches the MD5 published by Renate on [`temblast.com/ref/onyxldr.htm`](https://temblast.com/ref/onyxldr.htm) and MobileRead [`t=341084`](https://www.mobileread.com/forums/showthread.php?t=341084) / [`t=344195`](https://www.mobileread.com/forums/showthread.php?t=344195); both `bqx2`/`asus_peek` entries are also indexed under `7be49b72f9e43372` on [`temblast.com/ref/loaders.htm`](https://www.temblast.com/ref/loaders.htm))
  - SHA-256: **`b3e409558677f9b280fed7851e8cc66f0079ad78ef0b07519a3a98d86c14d41b`**
- **Fetch & verify reproducibly (never committed to Git):**
  ```sh
  python3 tools/recovery/fetch_artifacts.py --out-dir artifacts/external
  ```
  See [Sources, Licenses & Checksums](docs/edl-recovery/sources-and-checksums.md) for the pinned upstream `bkerler/Loaders` URL (revision `d204545`, verified `2026-12-12`).
- **[Download the Firehose programmer from Proton Drive](https://drive.proton.me/urls/74EAT9J9EG#3zfaIupntfnT)** — public folder for the standalone `bqx2_peek` file, not a recovery backup. [Verify the size and SHA-256](docs/edl-recovery/sources-and-checksums.md#public-firehose-mirror) before use.

---

## Current Status & Verification Matrix

| Capability | Status | Scope / Verification Notes |
|---|---|---|
| EDL communication (Sahara + Firehose XML) | **`VERIFIED_DEVICE`** | Sahara v2 ID read (`05c6:9008`), ELF64 RAM upload, `<nop value="ping" />`, `<configure>`, `<power value="reset" />` |
| eMMC geometry & partition reads | **`VERIFIED_DEVICE`** | `getstorageinfo` (`61,071,360` × `512` B, Samsung `DX68MB`), `boot`/`recovery`/`vbmeta`, empty `boot0`/`boot1` (LUN 1/2) |
| Full user-area eMMC backup & resume | **`VERIFIED_DEVICE`** | Full LUN 0 dump (`31,268,536,320` B in `22m31s`), SHA-256 manifest, chunked `--resume` |
| Primary & Backup GPT integrity | **`VERIFIED_DEVICE`** | Both GPTs read (`48` partitions), CRC-32 verified, matched 100% with stock sysfs & `rawprogram0.xml` |
| Bounded physical `<program>` write (4 KiB) | **`VERIFIED_DEVICE`** | `LUN 0`, `LBA 10354688..10354695` (`rawdump` center); full `128 MiB` `rawdump` diff verified only 4,096 B changed |
| Local restoration (4 KiB) | **`VERIFIED_DEVICE`** | Restored `original_target.bin`, byte-exact match across all `134,217,728` B of `rawdump` & unchanged both GPTs |
| Persistence across SoC resets | **`VERIFIED_DEVICE`** | Written pattern survived `<power value="reset"/>` → Android → fresh EDL; restored zeroes survived a 2nd EDL restart |
| Full-device restoration / unbrick | **`UNVERIFIED`** | `<erase>`, `<patch>`, repartition, and flashing `boot`/`recovery`/`system`/`xbl`/`abl`/`gpt` remain untested |
| Independent hardware EDL entry | **`UNVERIFIED`** | PCB `FORCE_USB_BOOT` test points & PBL fallback without `XBL`/`ABL` not tested on this Kon-Tiki 2 board |
| Complete eMMC power-loss persistence | **`UNVERIFIED`** | Soft/Android resets do not isolate physical `VCC`/`VCCQ` rail loss on attached battery/USB |

> [!WARNING]
> **Not a guaranteed full-device unbrick solution.** Do not claim compatibility with other ONYX BOOX models (e.g., Nova3 hardware includes a Wacom digitizer; Kon-Tiki 2 uses capacitive touch and shares only the `Nova3` platform DT lineage) unless independently verified.

## Supported Hardware

- **Tested unit:** ONYX BOOX Kon-Tiki 2 (`ro.product.device=Kon_Tiki2`), firmware `3.3.2-mc` build `13752` (`Android 10`), unlocked bootloader (`fastboot unlocked=yes`).
- **SoC / Memory:** Qualcomm SDM636 (`MSM_ID=0x000cc0e1`, `HWID=0x000cc0e100000000`, `OEM_ID=0x0000`, `MODEL_ID=0x0000`, default `PK_HASH=0x7be49b72...`).
- **Storage:** Samsung `DX68MB` eMMC (`31,268,536,320` B LUN 0 user area; `4 MiB` `boot0`/`boot1`; `4 MiB` `RPMB` excluded/blocked).

## Known Limitations & Protocol Quirks

- **`STORAGE_READ_FAILURE` root cause (Nova3 / MobileRead `t=344195`):** Historical `bkerler/edl` `--debugmode` injected `Verbose="True"` into `<configure>`, which the Feb 2018 Firehose parser rejected (`Call to stringToNumber failed`), leaving `disk sector size` at `0`. Passing numeric `Verbose="0"` avoids this failure completely.
- **Post-Sahara USB timing quirk (`Errno 110`):** Immediately after `SAHARA_DONE_RSP` boots `fhprg_bqx2_peek.bin`, the first XML `<nop />` write can fail once with `USB write error: [Errno 110] Operation timed out` while the programmer initializes eMMC/USB buffers. Wait **~2 s** and reconnect with `--skip-sahara` (or probe `<nop value="ping" />` without re-uploading the ELF).
- **`<nop />` & `<getstorageinfo>` ordering:** Attribute-less `<nop />` returns `NAK`; use `<nop value="ping" />`. Calling `<getstorageinfo>` before `<configure>` returns garbage values.
- **Deep-flash D+/GND cables:** Verified in stock `xbl.elf` (`fedl`) that non-SDP charger detection skips EDL trigger, matching community reports on Nova3 (`t=344195`).

---

## Getting Started (Default Read-Only Workflow)

> [!IMPORTANT]
> The default workflow is **strictly read-only**. `tools/recovery/firehose_ro.py` and `tools/recovery/edl_backup.py` contain no `<program>`, `<erase>`, or `<patch>` XML builders and block `LUN 3` (`RPMB`).

### 1. Host Prerequisites & Scoped USB Permissions (Linux)

Requires Python 3.10+, `uv` (or `pyusb` + `libusb-1.0`), and `adb`. Ensure a non-world-writable udev rule grants `05c6:9008` access to your user group (e.g. `adbusers`):

```sh
echo 'SUBSYSTEM=="usb", ATTR{idVendor}=="05c6", ATTR{idProduct}=="9008", GROUP="adbusers", MODE="0660"' | \
  sudo tee /etc/udev/rules.d/51-qualcomm-edl.rules
sudo udevadm control --reload-rules && sudo udevadm trigger --subsystem-match=usb --attr-match=idVendor=05c6
```

### 2. Fetch & Verify the Programmer

```sh
python3 tools/recovery/fetch_artifacts.py --out-dir artifacts/external
```

### 3. Enter EDL & Identify via Sahara Only (No Flash Upload)

```sh
timeout -k 1s 5s adb -d reboot edl
sleep 3
uv run --no-project --with pyusb python3 tools/recovery/sahara_id.py --json
```

### 4. Back Up eMMC User Area & Verify Integrity

Full procedure (disk space check ≥ 35 GiB, `read-gpt`, `edl_backup.py run --profile full-user-area --resume`, optional `boot0`/`boot1` read, and structural verification) is documented in [Read-Only Backup & Verification](docs/edl-recovery/backup-and-verification.md):

```sh
LOADER=artifacts/external/000cc0e100000000_7be49b72f9e43372_fhprg_bqx2_peek.bin
SHA=b3e409558677f9b280fed7851e8cc66f0079ad78ef0b07519a3a98d86c14d41b

uv run --no-project --with pyusb python3 tools/recovery/edl_backup.py run \
  --loader "$LOADER" --expected-sha256 "$SHA" \
  --profile full-user-area --chunk-sectors 16384 --resume --out-dir artifacts/private_backup

python3 tools/recovery/edl_backup.py verify --backup-dir artifacts/private_backup
```

Always exit Firehose cleanly with `<power value="reset" />` (never leave raw dumps inside Git). See [Bounded Write Validation](docs/edl-recovery/firehose-and-protocol.md#3-bounded-write--restore-validation-verified_device) if studying the isolated `tools/recovery/firehose_wr_test.py` harness.

---

## Documentation Index & Repository Structure

- **[English Documentation Hub](docs/edl-recovery/README.md)**
  - [Hardware Specifications, Partition Layout & Boot Chain](docs/edl-recovery/hardware-and-boot.md)
  - [Firehose Compatibility, Protocol Quirks & Write Validation](docs/edl-recovery/firehose-and-protocol.md)
  - [Read-Only Backup & Integrity Verification](docs/edl-recovery/backup-and-verification.md)
  - [Hardware & Software EDL Entry](docs/edl-recovery/hardware-edl-entry.md)
  - [Sources, Licenses & Artifact Checksums](docs/edl-recovery/sources-and-checksums.md)
  - [Unpublished Community Drafts (`bkerler/edl#125` & MobileRead)](docs/edl-recovery/community-drafts.md)
- **[EDL Recovery Research Report](EDL_RECOVERY_REPORT.md)** · [Historical Reverse-Engineering Notes](docs/reverse-engineering/edl.md) · [Hardware Entry Guide](docs/reverse-engineering/edl-hardware-entry.md)
- **`tools/recovery/`** — standalone Python recovery suite (`26` unit tests):
  - `sahara_id.py`, `firehose_ro.py`, `edl_backup.py`, `verify_backup.py` — Sahara ID, strictly read-only Firehose, resume backup, GPT/OTA verification
  - `firehose_wr_test.py` — strictly range-locked (`LUN 0`, `LBA 10354688..10354695`) write/restore validation utility (never modifies `firehose_ro.py`)
  - `fetch_artifacts.py`, `unpack_system.py`, `build_proton_archive.py`, `audit_public_privacy.py` — reproducible fetch, OTA unpacking, private archive assembly, privacy auditing

Run all unit tests offline:

```sh
python3 -m unittest discover -s tools/recovery -v
```

## Licensing & Attribution

- **Project source and docs:** Original tools/tests under `tools/` are MIT; original docs are CC-BY-SA-4.0. See [`LICENSE`](LICENSE) and [`LICENSE-DOCS`](LICENSE-DOCS), plus file-level SPDX notices.
- **Upstream references (not vendored):** Protocol behavior was cross-checked against [`bkerler/edl`](https://github.com/bkerler/edl) (`GPL-3.0`, audited at `2ce7cf2`); code in this repository is an independent `pyusb` implementation using Qualcomm XML command semantics.
- **Proprietary third-party binaries (`LICENSE_RESTRICTED`):** `000cc0e100000000_7be49b72f9e43372_fhprg_bqx2_peek.bin` (Qualcomm / Wingtech test-signed Firehose binary, no OSI license) and ONYX `update.upx` / extracted bootloader components are excluded from Git and fetched directly from upstream sources with hash verification.
- **Firehose mirror:** The owner-published Proton Drive link is in [Sources & Checksums](docs/edl-recovery/sources-and-checksums.md#public-firehose-mirror). The binary is third-party firmware and is not relicensed by this project.

## Related KontikiOS Repositories

- [`KontikiOS/kontikios`](https://github.com/KontikiOS/kontikios) — OS architecture, roadmap, Debian feasibility, and safety invariants
- [`KontikiOS/hw-discovery`](https://github.com/KontikiOS/hw-discovery) — Hardware specifications, DT, partition layout, E-Ink/OTA reverse engineering, M0/M1 tools
- [`KontikiOS/kernel`](https://github.com/KontikiOS/kernel) — Mainline Linux bring-up experiments, kernel configs, DTS, and RAM-only boot tools
