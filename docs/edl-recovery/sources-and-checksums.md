# Original Sources, Licenses & Artifact Checksums

All third-party binaries are **excluded from Git**. Use [`tools/recovery/fetch_artifacts.py`](../../tools/recovery/fetch_artifacts.py) to fetch and cryptographically verify them from their original upstream URLs.

## 1. Third-Party Artifacts & Checksums

| Artifact | Original URL | Version / Build | Size (B) | MD5 | SHA-256 | Class & License |
|---|---|---|---:|---|---|---|
| `000cc0e100000000_7be49b72f9e43372_fhprg_bqx2_peek.bin` | `https://github.com/bkerler/Loaders/raw/d204545de8cda512653ae286b73a364d1a4d0574/qualcomm/factory/sdm636/000cc0e100000000_7be49b72f9e43372_fhprg_bqx2_peek.bin` (also `qualcomm/factory/sdm630/000ac0e100000000_7be49b72f9e43372_fhprg_asus_peek.bin` at same rev) | Firehose build `Feb  4 2018 @ 00:51:33` (`Loaders` `d204545`, blob `6461308`), verified `2026-12-12` on `Kon_Tiki2` (`13752`) | `634,384` | `0f159e0b43ad95974e4ce507ee362aec` | `b3e409558677f9b280fed7851e8cc66f0079ad78ef0b07519a3a98d86c14d41b` | `LICENSE_RESTRICTED` (Proprietary Qualcomm/Wingtech test-signed binary; no OSI license — not committed to Git) |
| `edl_log_xml.zip` | `https://github.com/bkerler/edl/files/6978698/edl_log_xml.zip` | 2021-08-12 (`bkerler/edl#125`) | `4,703` | `85cc3fd296337ef1b9de112c1c982e05` | `962117f44d1e0292e28ed9f5b8d795a2f032ae9f755c1d7e44d75145fdcd85dc` | `PUBLIC` (Public GitHub issue logs + `rawprogram0.xml`) |
| `update.upx` | `https://onyx-boox.ru/files/kontiki2/update.upx` | `3.3.2-mc` build `13752` (ETag `"6728a2b9-73399059"`) | `1,933,152,345` | `f9b52a4de1c7fad4c565a644b464ce11` | `c2216ff75e87e0534dfb160074b048c3a11d14f1a5a35aa78b087dd284769fe0` | `LICENSE_RESTRICTED` (Proprietary ONYX firmware update) |
| `boot.img` (from `update.upx`) | Extracted from `update.upx` via `inspect_ota.py` | `3.3.2-mc` build `13752` | `12,973,352` | — | `bfb6f6e53c33ca32d488510dde49cc7be3fd5b6cf6bb78e3ededebf21782c1be` | `LICENSE_RESTRICTED` (Proprietary/GPL kernel+DTB vendor image) |
| `stock-recovery.img` (from `update.upx`) | Reconstructed via `rebuild_stock_recovery.py` | `3.3.2-mc` build `13752` | `19,252,524` | — | `151fbe43ba6c95f41c4d276704a692a8c778b91ced547d82840b7178945301bf` | `LICENSE_RESTRICTED` (Vendor recovery image) |
| `abl.elf` (from `update.upx`) | Extracted from `update.upx` | `3.3.2-mc` build `13752` | `151,552` | — | `c473e4579a77aadd17a021dfc4144aea8e494c1fff592f72e6d5252a76b9e905` | `LICENSE_RESTRICTED` (Proprietary/EDK2 QTI ABL) |
| `LinuxLoader.efi` (from `abl.elf`) | LZMA-decompressed from `abl.elf` (`0x3078`) | `3.3.2-mc` build `13752` | `380,944` | — | `b41192e8b11ee004ff615668e663271a51b1b9625e1d049d44176e7087c17bd7` | `LICENSE_RESTRICTED` (QTI/ONYX UEFI loader) |
| `xbl.elf` (from `update.upx`) | Extracted from `update.upx` | `3.3.2-mc` build `13752` | `2,564,105` | — | `dc7c0d728ba496f3f91f0cc155664123d3979bc42385c45b789c74948d16bf63` | `LICENSE_RESTRICTED` (Proprietary QTI XBL) |

## 2. Reference Repositories & Threads

- `bkerler/edl`: `https://github.com/bkerler/edl` (audited at commit `2ce7cf2d8e7767e0d7f1bba9b25905a5095f85c4`, GPLv3)
- `bkerler/edl#125`: `https://github.com/bkerler/edl/issues/125`
- `bkerler/Loaders`: `https://github.com/bkerler/Loaders` (pinned commit `d204545de8cda512653ae286b73a364d1a4d0574`)
- Renate's ONYX Loader Table: `https://temblast.com/ref/onyxldr.htm` (updated 2026-10-21)
- Renate's Qualcomm Firehose Loaders Index: `https://www.temblast.com/ref/loaders.htm` (HWID / `PK_HASH` / MD5 cross-reference catalog)
- MobileRead Kon-Tiki 2 thread: `https://www.mobileread.com/forums/showthread.php?t=341084`
- MobileRead Nova 3 bricked thread: `https://www.mobileread.com/forums/showthread.php?t=344195`

## 3. Automatic Fetch & Verification

```sh
# Fetch Firehose programmer + issue #125 ZIP into gitignored artifacts/external/
python3 tools/recovery/fetch_artifacts.py --out-dir artifacts/external

# Also fetch the 1.93 GB official OTA update.upx (optional)
python3 tools/recovery/fetch_artifacts.py --out-dir artifacts/external --include-ota
```

## 4. Long-Term Preservation & External Mirrors

- **Project licensing:** Original recovery tools/tests are MIT and original documentation is CC-BY-SA-4.0; see the repository license files and [`THIRD_PARTY_NOTICES.md`](../../THIRD_PARTY_NOTICES.md). The PyUSB-based EDL implementation is independently written and cross-referenced against [`bkerler/edl`](https://github.com/bkerler/edl) (`GPL-3.0`); that source is not copied or bundled.
- **Third-party firmware (`LICENSE_RESTRICTED`):** The programmer and ONYX `update.upx` are not covered by the project license and remain outside Git. The owner separately publishes the tested programmer through the [Proton Drive mirror](#public-firehose-mirror); the OTA is not mirrored.
- **`QC_SDM636.bin` provenance:** Historically cited in `bkerler/edl#125` (`mergen3107`); original file has not been recovered or compared against `fhprg_bqx2_peek.bin` — binary equivalence is **not** claimed.

### Public Firehose mirror

**[Proton Drive — KontikiOS](https://drive.proton.me/urls/74EAT9J9EG#3zfaIupntfnT)** is a public folder, not a direct binary URL. On 2026-12-12 UTC it opened without signing in and contained only the file below. The downloaded copy matched the local reference from §1 byte for byte. This host check establishes file identity, not redistribution rights or compatibility with other devices. The automated fetcher still uses the pinned upstream source.

```text
000cc0e100000000_7be49b72f9e43372_fhprg_bqx2_peek.bin
Size:   634384 bytes
SHA256: b3e409558677f9b280fed7851e8cc66f0079ad78ef0b07519a3a98d86c14d41b
```

Compare the downloaded file with **both** values before use. Reject any mismatch. This is the tested alternative, not a recovered copy of `QC_SDM636.bin`.

Never share the [private recovery archive](backup-and-verification.md#4-private-archive-for-long-term-storage-proton-drive), its staging directory, or their parent folder. They contain device-specific data. The OTA package is not part of this mirror.
