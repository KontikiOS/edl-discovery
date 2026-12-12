# Unpublished Community Drafts (`bkerler/edl#125` & MobileRead)

> [!NOTE]
> These drafts are **NOT published automatically**. Review before posting manually. All device-unique serials, partition GUIDs, and private dump hashes are omitted.

---

## Draft 1 — GitHub Issue `bkerler/edl#125`

**Target:** `https://github.com/bkerler/edl/issues/125`

```markdown
Following up on the earlier Kon-Tiki 2 report and the question about `QC_SDM636.bin`:

We verified Sahara and read-only Firehose behavior on an **ONYX BOOX Kon-Tiki 2** (firmware `3.3.2-mc`, build `13752`, Qualcomm SDM636, Samsung `DX68MB` eMMC):

1. **Programmer identification & verification:**
   - `000cc0e100000000_7be49b72f9e43372_fhprg_bqx2_peek.bin` from `bkerler/Loaders` (`d204545de8cda512653ae286b73a364d1a4d0574`, size `634,384` B, SHA-256 `b3e409558677f9b280fed7851e8cc66f0079ad78ef0b07519a3a98d86c14d41b`) has **MD5 `0f159e0b43ad95974e4ce507ee362aec`**, matching Renate's hash (`onyxldr.htm`) and the `fhprg_asus_peek.bin` blob (`6461308d...`).
   - Sahara reports `Sahara v2`, `HWID=0x000cc0e100000000` (`MSM_ID=0x000cc0e1`, `OEM_ID=0x0000`, `MODEL_ID=0x0000`), and Qualcomm's default `secboot_sha2_root` (`PK_HASH=0x7be49b72f9e4337223ccb84d6eccca4e61ce16e3602ac2008cb18b75babe6d09`).

2. **Confirmed read-only Firehose behavior & protocol quirks:**
   - `fhprg_bqx2_peek.bin` (build date `Feb  4 2018 @ 00:51:33`, `TargetName=MSM8996`) initializes eMMC cleanly with `Verbose="0"` and `MaxPayloadSizeToTargetInBytes="32768"`.
   - Note two quirks in this programmer's XML parser:
     - `<nop />` without attributes returns `NAK` (`XML not formed correctly. Could not find '=' character`), whereas `<nop value="ping" />` returns `ACK`.
     - `<getstorageinfo>` before `<configure>` returns uninitialized garbage (`0x14018be6`), whereas after `<configure>` it returns accurate `DX68MB` geometry (`61,071,360` sectors × `512` B, `num_physical=4`).
   - Primary/backup GPT CRCs and all 48 partition extents matched `rawprogram0.xml` from `edl_log_xml.zip` 100%, and readbacks of `boot`/`recovery` matched the official `13752` OTA byte-for-byte. (Also note that in `edlclient/Library/firehose_client.py` `2ce7cf2`, the `gpt` subcommand still has `write_handle.write(data)` commented out.)

Write/program/erase operations were intentionally **not** tested.
```

---

## Draft 2 — MobileRead Thread `t=341084` (Kon-Tiki 2)

**Target:** `https://www.mobileread.com/forums/showthread.php?t=341084`

```text
Quick technical confirmation for Kon-Tiki 2 owners looking for verified EDL read-only backup details:

1. Programmer MD5/SHA-256:
The working loader `000cc0e100000000_7be49b72f9e43372_fhprg_bqx2_peek.bin` (634,384 bytes) has MD5 `0f159e0b43ad95974e4ce507ee362aec` (matching Renate's hash) and SHA-256 `b3e409558677f9b280fed7851e8cc66f0079ad78ef0b07519a3a98d86c14d41b`.

2. Verified read-only results on stock 3.3.2-mc (build 13752):
- Sahara reports `HWID=0x000cc0e100000000` and default `PK_HASH=0x7be49b72f9e4337223ccb84d6eccca4e61ce16e3602ac2008cb18b75babe6d09`.
- Firehose initializes Samsung `DX68MB` eMMC (`61,071,360` × 512 B = 31,268,536,320 B user area).
- Primary and backup GPT (48 partitions), `boot`, `recovery`, `vbmeta` (all zeros on 13752), full LUN 0 user area, and `boot0`/`boot1` (4 MiB each, all zeros on this unit) were read and verified against official OTA `boot.img` / reconstructed recovery.
- Clean exit back to Android without touching flash works via Firehose `<power value="reset"/>`.

Note: Only read-only operations were tested; Firehose flashing/writing (`program`/`erase`) and physical PCB test points on Kon-Tiki 2 remain untested.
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
