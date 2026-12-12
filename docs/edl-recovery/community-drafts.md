# Unpublished Community Drafts (`bkerler/edl#125` & MobileRead)

> [!NOTE]
> These drafts are **NOT published automatically**. Review before posting manually. All device-unique serials, partition GUIDs, and private dump hashes are omitted.

---

## Draft 1 — GitHub Issue `bkerler/edl#125`

**Target:** `https://github.com/bkerler/edl/issues/125`

```markdown
Following up on the earlier Kon-Tiki 2 report and the question about `QC_SDM636.bin`:

We verified Sahara and Firehose behavior (full read-only backup + bounded 4 KiB `<program>` write/restore validation) on an **ONYX BOOX Kon-Tiki 2** (firmware `3.3.2-mc`, build `13752`, Qualcomm SDM636, Samsung `DX68MB` eMMC):

1. **Programmer identification & relationship to `QC_SDM636.bin`:**
   - The original `QC_SDM636.bin` file used by `mergen3107` was not recovered from the earlier attachments and has not been byte-compared; we do not assume binary equivalence.
   - Our experimentally verified working alternative is `000cc0e100000000_7be49b72f9e43372_fhprg_bqx2_peek.bin` from `bkerler/Loaders` (`d204545de8cda512653ae286b73a364d1a4d0574`, size `634,384` B, SHA-256 `b3e409558677f9b280fed7851e8cc66f0079ad78ef0b07519a3a98d86c14d41b`, **MD5 `0f159e0b43ad95974e4ce507ee362aec`**, matching Renate's `onyxldr.htm` hash and `fhprg_asus_peek.bin` blob `6461308d...`).
   - Sahara reports `Sahara v2`, `HWID=0x000cc0e100000000` (`MSM_ID=0x000cc0e1`, `OEM_ID=0x0000`, `MODEL_ID=0x0000`), and Qualcomm's default `secboot_sha2_root` (`PK_HASH=0x7be49b72f9e4337223ccb84d6eccca4e61ce16e3602ac2008cb18b75babe6d09`).

2. **Confirmed Firehose behavior & protocol quirks:**
   - `fhprg_bqx2_peek.bin` (build date `Feb  4 2018 @ 00:51:33`, `TargetName=MSM8996`) initializes eMMC cleanly with `Verbose="0"` and `MaxPayloadSizeToTargetInBytes="32768"` (`ZlpAwareHost="1"`).
   - Note three quirks in this programmer:
     - `<nop />` without attributes returns `NAK` (`XML not formed correctly. Could not find '=' character`), whereas `<nop value="ping" />` returns `ACK`.
     - `<getstorageinfo>` before `<configure>` returns uninitialized garbage (`0x14018be6`), whereas after `<configure>` it returns accurate `DX68MB` geometry (`61,071,360` sectors × `512` B, `num_physical=4`).
     - Right after `SAHARA_DONE_RSP` boots Firehose into RAM, an immediate `<nop />` write can fail once with USB timeout (`Errno 110`) while Firehose initializes; waiting ~2 s and reconnecting without re-uploading (`already_firehose`) succeeds cleanly.
   - Primary/backup GPT CRCs and all 48 partition extents matched `rawprogram0.xml` from `edl_log_xml.zip` 100%, and readbacks of `boot`/`recovery` matched the official `13752` OTA byte-for-byte. (Also note that in `edlclient/Library/firehose_client.py` `2ce7cf2`, the `gpt` subcommand still has `write_handle.write(data)` commented out.)
   - **Controlled write/restore validation:** Disassembly shows the VIP validation flag in `fhprg_bqx2_peek.bin` defaults to `0` at startup. A bounded `4,096`-byte `<program>` write + restore inside the all-zero center of `rawdump` (`LUN 0`, `LBA 10354688..10354695`) succeeded, changed no other bytes in `rawdump` (`128 MiB`) or primary/backup GPTs, persisted across full SoC resets via Android + fresh EDL sessions for both pattern write and original zero restore, and returned cleanly to stock Android.

Full multi-partition flashing / `<erase>` / `<patch>` and physical PCB test points remain untested.
```

---

## Draft 2 — MobileRead Thread `t=341084` (Kon-Tiki 2)

**Target:** `https://www.mobileread.com/forums/showthread.php?t=341084`

```text
Quick technical confirmation for Kon-Tiki 2 owners looking for verified EDL backup and write details:

1. Programmer MD5/SHA-256 (`QC_SDM636.bin` vs `fhprg_bqx2_peek.bin`):
Note that the original `QC_SDM636.bin` bytes from #125 have never been recovered for hash comparison (so binary equivalence is unknown). Our verified working programmer on Kon-Tiki 2 is `000cc0e100000000_7be49b72f9e43372_fhprg_bqx2_peek.bin` (634,384 bytes), MD5 `0f159e0b43ad95974e4ce507ee362aec` (matching Renate's hash) and SHA-256 `b3e409558677f9b280fed7851e8cc66f0079ad78ef0b07519a3a98d86c14d41b`.

2. Verified results on stock 3.3.2-mc (build 13752):
- Sahara reports `HWID=0x000cc0e100000000` and default `PK_HASH=0x7be49b72f9e4337223ccb84d6eccca4e61ce16e3602ac2008cb18b75babe6d09`.
- Firehose initializes Samsung `DX68MB` eMMC (`61,071,360` × 512 B = 31,268,536,320 B user area). Note: wait ~2 s after `SAHARA_DONE_RSP` before sending the first `<nop value="ping" />` (or probe `already_firehose`) so the host does not hit USB timeout `Errno 110` while Firehose finishes starting up.
- Primary and backup GPT (48 partitions), `boot`, `recovery`, `vbmeta` (all zeros on 13752), full LUN 0 user area, and `boot0`/`boot1` (4 MiB each, all zeros on this unit) were read and verified against official OTA `boot.img` / reconstructed recovery.
- Controlled bounded write & restore (`<program>` of 4,096 bytes in the all-zero center of `rawdump`, `LUN 0` LBA `10354688..10354695`) succeeded, left primary/backup GPT CRCs and the rest of `rawdump` untouched, and persisted across full Android reboots + two separate EDL restarts for both write and restore.
- Clean exit back to Android works via Firehose `<power value="reset"/>`.

Note: Full device unbrick (`erase`, `patch`, multi-partition flashing) and physical PCB test points on Kon-Tiki 2 remain untested/unverified.
```

---

## Draft 3 — MobileRead Thread `t=344195` (Nova 3 `STORAGE_READ_FAILURE` Root Cause)

**Target:** `https://www.mobileread.com/forums/showthread.php?t=344195`

```text
For anyone hitting the `Attribute 'SECTOR_SIZE_IN_BYTES'=512 must be equal to disk sector size 0` / `ERROR 4: Line 2226: STORAGE_READ_FAILURE` error seen earlier in this thread with `000cc0e100000000_7be49b72f9e43372_fhprg_bqx2_peek.bin`:

Looking closely at the debug log in post #21, the failure was caused by passing `--debugmode` to that 2021 `edl.py` version:
- `--debugmode` injected `Verbose="True"` into `<configure .../>`.
- The programmer rejected it with:
  `Call to stringToNumber failed on attribute 'Verbose' with value 'True'` -> `AssignAttribute failed` -> `NAK`.
- Because `<configure>` failed, eMMC never initialized and `disk sector size` remained `0`, causing every subsequent `<read>` to fail with `STORAGE_READ_FAILURE`.

Running without `--debugmode` (or using `Verbose="0"` and `<nop value="ping" />` since `<nop />` without attributes is also rejected by this 2018 Firehose parser) initializes `eMMC` cleanly and reads GPT and partitions normally.

Also confirmed in stock SDM636 `xbl.elf` (`fedl` routine): XBL skips its USB charger EDL check when charger type is `DCP_CHARGER` or `INVALID`, which explains why standard D+/GND deep-flash cables failed on Nova 3 here.
```
