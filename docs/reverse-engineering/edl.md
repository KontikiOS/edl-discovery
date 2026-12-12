# Historical EDL & Loader Provenance Research (M1 Pre-Validation Archive)

> [!NOTE]
> This document preserves the historical **M1 offline provenance analysis** (`2026-12-11`) conducted prior to hardware Firehose validation. For the current verified Sahara/Firehose read, backup, and bounded 4 KiB write/restore validation results (`2026-12-12`), see [EDL_RECOVERY_REPORT.md](../../EDL_RECOVERY_REPORT.md) and [Firehose Compatibility & Quirks](../edl-recovery/firehose-and-protocol.md).

## M1 Historical Gates (Before Live Programmer Upload)

Prior to obtaining verified Sahara identification on the device, M1 verified USB `05c6:9008` entry and Power-button exit without loading a programmer (`NO-GO` until origin, SHA-256, chip/OEM keys, and eMMC bounds were established).

**`VERIFIED_SOURCE` (`bkerler/edl`):** [`bkerler/edl`](https://github.com/bkerler/edl) implements Sahara and Firehose (`gpt`, `rs`, `rl`, `r`), typically on `05c6:9008` (`05c6:900e` is diagnostic memory-dump mode, not EDL). Matching SoC SKU alone does not guarantee PBL acceptance.

| Evidence Item | Historical M1 Status |
|---|---|
| [`bkerler/edl#125`](https://github.com/bkerler/edl/issues/125#issue-969625510) & [progress fix follow-up](https://github.com/bkerler/edl/issues/125#issuecomment-898057184) (Aug 2021) | `COMMUNITY_REPORTED`: log shows `QC_SDM636.bin` Sahara upload, `NOP`, and initial `boot` read (`256/131,072` sectors = `0.2%`). Exact `QC_SDM636.bin` bytes/SHA-256 remain unrecovered; binary equivalence is **not** claimed. |
| [Kon-Tiki 2 Magisk report](https://www.mobileread.com/forums/showpost.php?p=4144874) | `COMMUNITY_REPORTED`: historical Magisk root on an older firmware build; not reproduced on `3.3.2-mc` (`13752`). |
| [Stock recovery posts](https://www.mobileread.com/forums/showpost.php?p=4145814), [ramdisk](https://www.mobileread.com/forums/showpost.php?p=4145884), [fastboot caveat](https://www.mobileread.com/forums/showpost.php?p=4146072) | `COMMUNITY_REPORTED`: stock recovery access without PC; does not prove stock recovery from a damaged boot chain. |
| Note Air 1 Firehose notes | `COMMUNITY_REPORTED`: SDM636 `000cc0e100000000` with `...7be49b72f9e43372...bqx2_peek`; generic OEM loaders stalled on GPT. |
| Physical PCB test points & cold-boot EDL | `UNVERIFIED` / `UNKNOWN` on this Kon-Tiki 2 unit. Do not carry over Nova3/Note Air 1 disassembly assumptions without visual verification. |

## Host Audit & Pre-Validation Plan

- **`VERIFIED_SOURCE`:** Audited `bkerler/edl` at [`2ce7cf2d8e7767e0d7f1bba9b25905a5095f85c4`](https://github.com/bkerler/edl/tree/2ce7cf2d8e7767e0d7f1bba9b25905a5095f85c4). In that revision, `edl gpt` in [`firehose_client.py`](https://github.com/bkerler/edl/blob/2ce7cf2d8e7767e0d7f1bba9b25905a5095f85c4/edlclient/Library/firehose_client.py#L230-L259) prints `Dumped` while `write_handle.write(data)` is commented out.
- **`VERIFIED_DEVICE`:** M1 confirmed `mmcblk0/size=61071360` and `logical_block_size=512` (`31,268,536,320` B), defining primary GPT (`LBA 0..33`) and backup GPT (`LBA 61,071,327..61,071,359`) read slices validated by `tools/recovery/verify_backup.py`.
- All raw dumps, partitions, and `manifest.json` remain strictly private outside Git (`artifacts/`).

## Public Programmer Provenance Trace (2026-12-11)

- **`VERIFIED_SOURCE`:** Prior to issue `#125`, `bkerler/edl` [`01f84bf`](https://github.com/bkerler/edl/tree/01f84bf99a21ba4d378e17444a1dba7f7edb0c49) pinned `bkerler/Loaders` at `d204545de8cda512653ae286b73a364d1a4d0574`, containing [`qualcomm/factory/sdm636/000cc0e100000000_7be49b72f9e43372_fhprg_bqx2_peek.bin`](https://github.com/bkerler/Loaders/blob/d204545de8cda512653ae286b73a364d1a4d0574/qualcomm/factory/sdm636/000cc0e100000000_7be49b72f9e43372_fhprg_bqx2_peek.bin) ([Git blob `6461308...`](https://api.github.com/repos/bkerler/Loaders/git/blobs/6461308d3c49f77dd87e9b0d628315b4b6203677), `634,384` B, SHA-256 `b3e409558677f9b280fed7851e8cc66f0079ad78ef0b07519a3a98d86c14d41b`, MD5 `0f159e0b43ad95974e4ce507ee362aec`).
- **`VERIFIED_SOURCE`:** Across pre-reorganization `Loaders` ([`4fdea5f`](https://github.com/bkerler/Loaders/tree/4fdea5fbd3073e639b8dc1b1e8a8292042db0abf)), `First release` ([`69c7ddf`](https://github.com/bkerler/Loaders/commit/69c7ddfb8af182d6fe618342c8958fc1d219bd01), 2021-01-15), Oct 2022 [`b39741a`](https://github.com/bkerler/Loaders/tree/b39741a9b96160755b963819d52dfe589f7a3a62), and Dec 2022 [`06b48db`](https://github.com/bkerler/Loaders/tree/06b48dbc3b3aea2f33f09aeb54953fd2113e6939), blob `6461308...` appeared identically under three paths (`bqx2_peek` SDM636, `asus_peek` SDM630, and `asus_wingtech/`). No file named `QC_SDM636.bin` exists in those trees or in `Firehose-Finder` ([2021](https://github.com/hoplik/Firehose-Finder/tree/8bc2346ed39e4d714ceca6119c1faa46f4d82111), [2022](https://github.com/hoplik/Firehose-Finder/tree/1fc2b6beb7befbbf814dfbdcbe1b618c82667d26)).
- **`VERIFIED_SOURCE`:** The ELF64 AArch64 programmer embeds an X.509 certificate chain (`SecTools Test User` → `WINGTECH Attestation CA` → `WINGTECH Root CA 1`). Its Qualcomm/Wingtech sub-certificates differ from OTA `xbl.elf`'s root/SubCA, yet later hardware validation (`2026-12-12`) confirmed Kon-Tiki 2 PBL accepts it (`OEM_ID=0`, `MODEL_ID=0`, default `PK_HASH=7be49b72...`).
- **`VERIFIED_SOURCE` (`edl_log_xml.zip`):** Archive SHA-256 `962117f44d1e0292e28ed9f5b8d795a2f032ae9f755c1d7e44d75145fdcd85dc`. All 48 partition rows in `rawprogram0.xml` (`512` B/sector, LUN 0, `userdata` LBA `10,682,368..61,071,326`) match live sysfs and [`hw-discovery` partition layout](https://github.com/KontikiOS/hw-discovery/blob/main/docs/reverse-engineering/partition-layout.md). The `Supported functions` banner (`18` functions) matches standard host logs and is not a cryptographic fingerprint.
- **2026-12-11 18:32 UTC:** Posted an inquiry in [`bkerler/edl#125`](https://github.com/bkerler/edl/issues/125#issuecomment-7630731398) asking for `QC_SDM636.bin` source path/hash if still archived.
- **Power-button recovery (`VERIFIED_SOURCE`):** Official ONYX Kon-Tiki 2 manual p. 13 ([ONYX support page](https://onyx-boox.ru/support/boox_kontiki2)): hold Power ~20 s, release, wait a few seconds, hold Power ~3 s. Confirmed working from non-programmer EDL and `05c6:900e`.
