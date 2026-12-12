# KonOS — ONYX BOOX Kon-Tiki 2 EDL Recovery Documentation

English technical reference for Qualcomm Emergency Download (EDL, `05c6:9008`) read-only diagnostics, backup, and recovery preparation on the **ONYX BOOX Kon-Tiki 2** (`Kon_Tiki2`, Qualcomm SDM636, Nova3 board family, Samsung `DX68MB` eMMC, stock firmware `3.3.2-mc` build `13752`).

> [!IMPORTANT]
> **Verification boundary:**
> - **Experimentally verified (`VERIFIED_DEVICE`):** Sahara identification, RAM loading of the Firehose programmer, eMMC initialization (`configure` + `getstorageinfo`), primary/backup GPT verification, repeat-read SHA-256 + OTA structure matching (`boot`, `recovery`, `vbmeta`), safe reading of empty `boot0`/`boot1`, interrupted read `--resume`, and non-destructive exit via `<power value="reset"/>`.
> - **NOT verified (`UNKNOWN` / `UNVERIFIED`):** Firehose flash write/erase (`program`, `erase`, `patch`), full device unbrick/restore, and physical PCB test-point entry on this specific Kon-Tiki 2 unit. Treat EDL write/restore and independent hardware EDL entry as **unverified**.

## Artifact Classification (`PUBLIC` / `PRIVATE` / `LICENSE_RESTRICTED`)

| Class | Contents | Storage / Distribution Rule |
|---|---|---|
| **`PUBLIC`** | English & Russian documentation (`docs/edl-recovery/*`, `EDL_RECOVERY_REPORT.md`, `docs/reverse-engineering/edl-hardware-entry.md`), clean read-only tools & unit tests (`tools/recovery/*.py`), sanitized JSON summaries with redacted serials and no partition GUIDs, and public issue #125 logs (`edl_log_xml.zip` via fetch). | Safe for public Git commit. Audited via `tools/recovery/audit_public_privacy.py`. |
| **`PRIVATE`** | Full eMMC user-area raw dump (`mmcblk0_user_area.raw`, 31.27 GB), `gpt_main0.bin`/`gpt_backup0.bin` (contain disk/partition UUIDs), individual dumps (`boot.img`, `recovery.img`, `vbmeta.img`, `boot0.bin`, `boot1.bin`), `userdata` (forceencrypt), device-unique partitions (`onyxconfig`, `persist`, `modemst*`, `fsg/fsc`, `ddr`), raw chip/eMMC serials, `manifest.json` containing dump digests, and the Proton Drive backup archive. | **Never commit to Git.** Keep encrypted/offline (e.g., Proton Drive + `artifacts/` gitignored). |
| **`LICENSE_RESTRICTED`** | Third-party proprietary binaries fetched from original sources (`000cc0e100000000_7be49b72f9e43372_fhprg_bqx2_peek.bin`, official ONYX OTA `update.upx`, and OTA-extracted `abl.elf`, `xbl.elf`, `boot.img`, `stock-recovery.img`). | **Never commit to Git or redistribute.** Fetch reproducibly from original URLs with `tools/recovery/fetch_artifacts.py` and verify MD5/SHA-256. |

## Documentation Index

1. [Hardware Specifications, Partition Layout & Boot Chain](hardware-and-boot.md)
2. [Verified Firehose Compatibility, Protocol Quirks & Troubleshooting](firehose-and-protocol.md)
3. [Read-Only Backup Procedure & Integrity Verification](backup-and-verification.md)
4. [Hardware & Software EDL Entry](hardware-edl-entry.md)
5. [Original Sources, Licenses & Artifact Checksums](sources-and-checksums.md)
6. [Unpublished Community Drafts (`bkerler/edl#125` & MobileRead)](community-drafts.md)
