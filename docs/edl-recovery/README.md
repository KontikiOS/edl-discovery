# KontikiOS — ONYX BOOX Kon-Tiki 2 EDL Recovery Documentation

English technical reference for Qualcomm Emergency Download (EDL, `05c6:9008`) read-only diagnostics, backup, and recovery preparation on the **ONYX BOOX Kon-Tiki 2** (`Kon_Tiki2`, Qualcomm SDM636, Nova3 board family, Samsung `DX68MB` eMMC, stock firmware `3.3.2-mc` build `13752`).

> [!IMPORTANT]
> **Verification boundary:**
> - **Evidence tags:** Follow KontikiOS verification rules: `VERIFIED_DEVICE`, `VERIFIED_SOURCE`, `COMMUNITY_REPORTED`, `INFERRED`, and `UNKNOWN`.
- **Historical origin:** Split from the original `KonOS` research repository; [`edl-discovery`](https://github.com/KontikiOS/edl-discovery) hosts all EDL/Sahara/Firehose docs and tools.
>   - `EDL Read`: Sahara identification, RAM loading of Firehose, eMMC `configure` + `getstorageinfo`, primary/backup GPT verification, repeat-read SHA-256 + OTA matching (`boot`, `recovery`, `vbmeta`), safe reading of empty `boot0`/`boot1`, full LUN 0 dump (`31,268,536,320` B), interrupted read `--resume`, and `<power value="reset"/>`.
>   - `EDL Write`, `EDL Local Restore`, `Write Persistence`, `Restore Persistence`: Bounded 4 KiB `<program>` write & restore inside the all-zero center of `rawdump` (`LUN 0`, `LBA 10354688..10354695`), proving only those `4,096` B changed in `rawdump`, intact primary/backup GPT CRCs, persistence of the written pattern across `<power value="reset"/>` → Android → fresh EDL session, byte-exact restore of all `134,217,728` B of `rawdump`, and persistence of that restore across a second EDL restart.
> - **NOT verified (`UNVERIFIED`):**
>   - `Full Device Restore`: multi-partition flashing, `<erase>`, `<patch>`, GPT rewriting, or flashing critical partitions (`xbl`, `abl`, `boot`, `recovery`, `persist`).
>   - `Independent Hardware EDL Entry`: physical PCB test-point entry on this specific Kon-Tiki 2 unit.

## Verification Status Matrix

| Capability | Status | Scope / Notes |
|---|---|---|
| `EDL Read` | `VERIFIED_DEVICE` | Sahara v2, Firehose read-only probe, GPTs, `boot`/`recovery`/`vbmeta`, `boot0`/`boot1`, full user area, `--resume` |
| `EDL Write` | `VERIFIED_DEVICE` | Bounded `<program>` of `4,096` B (`LUN 0`, `LBA 10354688..10354695`) with full `rawdump` diff verification |
| `EDL Local Restore` | `VERIFIED_DEVICE` | Byte-exact restoration of `4,096` B + unchanged `128 MiB` `rawdump` and primary/backup GPTs |
| `Write Persistence` | `VERIFIED_DEVICE` | Pattern SHA-256 (`1d8a0b9d...`) survived full SoC reset through Android + fresh Sahara upload |
| `Restore Persistence` | `VERIFIED_DEVICE` | Restored `rawdump` SHA-256 (`254bcc3f...`) and both GPTs survived a 2nd EDL restart via Android |
| `Full Device Restore` | `UNVERIFIED` | `<erase>`, `<patch>`, repartition, and flashing `boot`/`recovery`/`system`/`xbl`/`abl` remain untested |
| `Independent Hardware EDL Entry` | `UNVERIFIED` | PCB test points (`FORCE_USB_BOOT`) and PBL fallback without `XBL`/`ABL` not physically tested on this unit |

## Artifact Classification (`PUBLIC` / `PRIVATE` / `LICENSE_RESTRICTED`)

| Class | Contents | Storage / Distribution Rule |
|---|---|---|
| **`PUBLIC`** | English documentation (`docs/edl-recovery/*`, `EDL_RECOVERY_REPORT.md`, `docs/reverse-engineering/*`), read-only tools + strictly bounded write-validation harness & unit tests (`tools/recovery/*.py`), sanitized JSON summaries with redacted serials and no partition GUIDs, and public issue #125 logs (`edl_log_xml.zip` via fetch). | Safe for public Git commit. Audited via `tools/recovery/audit_public_privacy.py`. |
| **`PRIVATE`** | Full eMMC user-area raw dump (`mmcblk0_user_area.raw`, 31.27 GB), `gpt_main0.bin`/`gpt_backup0.bin` (contain disk/partition UUIDs), individual dumps (`boot.img`, `recovery.img`, `vbmeta.img`, `boot0.bin`, `boot1.bin`), `userdata` (forceencrypt), device-unique partitions (`onyxconfig`, `persist`, `modemst*`, `fsg/fsc`, `ddr`), raw chip/eMMC serials, `manifest.json` containing dump digests, and the Proton Drive backup archive. | **Never commit to Git.** Keep encrypted/offline (e.g., Proton Drive + `artifacts/` gitignored). |
| **`LICENSE_RESTRICTED`** | Third-party proprietary binaries: the Firehose programmer, official ONYX OTA `update.upx`, and extracted `abl.elf`, `xbl.elf`, `boot.img`, `stock-recovery.img`. | **Never commit to Git.** The owner separately publishes only the tested Firehose programmer on [Proton Drive](sources-and-checksums.md#public-firehose-mirror); it is not covered by the project license. Fetch reproducibly from the pinned upstream and verify MD5/SHA-256. Do not share the private backup archive or OTA. |

## Documentation Index

1. [Hardware Specifications, Partition Layout & Boot Chain](hardware-and-boot.md)
2. [Verified Firehose Compatibility, Protocol Quirks & Troubleshooting](firehose-and-protocol.md)
3. [Read-Only Backup Procedure & Integrity Verification](backup-and-verification.md)
4. [Hardware & Software EDL Entry](hardware-edl-entry.md)
5. [Original Sources, Licenses & Artifact Checksums](sources-and-checksums.md)
6. [Unpublished Community Drafts (`bkerler/edl#125` & MobileRead)](community-drafts.md)

See also sibling KontikiOS repositories: [`kontikios`](https://github.com/KontikiOS/kontikios), [`hw-discovery`](https://github.com/KontikiOS/hw-discovery), and [`kernel`](https://github.com/KontikiOS/kernel).
