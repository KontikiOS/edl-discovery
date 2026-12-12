# KontikiOS — Qualcomm EDL Recovery Research Report

**Device:** ONYX BOOX Kon-Tiki 2 (`Kon_Tiki2`, Qualcomm SDM636, Nova3 board family, Samsung `DX68MB` eMMC, stock firmware `3.3.2-mc`, build `13752`).
**Historical context:** Initial EDL research originated on the `edl-recovery-research` branch of the legacy `KonOS` repository before splitting into [`KontikiOS/edl-discovery`](https://github.com/KontikiOS/edl-discovery).
The [original Russian lab notes](https://github.com/KontikiOS/edl-discovery/blob/5fc2e1d1f86982f2886330ae869f92a9fe1dea14/EDL_RECOVERY_REPORT.md#L66-L175) preserve the host-tool review, protocol observations and readback comparisons. They are historical evidence, not instructions to repeat the write test.

> [!IMPORTANT]
> **Verification boundary:** This research experimentally confirms **read-only EDL diagnostics and full user-area backup** plus **controlled bounded local `<program>` write and restoration of 4 KiB** (`LUN 0`, center of partition `rawdump`, `LBA 10354688..10354695`), with persistence verified across two full EDL/Android restarts.
> **Full-device unbrick / multi-partition flashing (`Full Device Restore` — flashing `boot`/`recovery`/`system`/`xbl`/`abl`/`gpt`, `<erase>`, `<patch>`) and `Independent Hardware EDL Entry` (PCB test points on this unit) were NOT tested and remain `UNVERIFIED`.**

## Summary Status Matrix

| Capability | Status | Evidence Basis |
|---|---|---|
| `EDL Read` | `VERIFIED_DEVICE` | Sahara v2, `<configure>`, `<getstorageinfo>`, GPTs, `boot`/`recovery`/`vbmeta`, `boot0`/`boot1`, full LUN 0 (`31,268,536,320` B), `--resume` |
| `EDL Write` | `VERIFIED_DEVICE` | Bounded `<program>` of `4,096` B (`LUN 0`, `LBA 10354688..10354695` inside `rawdump`) with full `128 MiB` `rawdump` diff check |
| `EDL Local Restore` | `VERIFIED_DEVICE` | Byte-exact restore of original `4,096` B (`rawdump_byte_exact_restored=true`) and unchanged primary/backup GPTs |
| `Write Persistence` | `VERIFIED_DEVICE` | Test pattern SHA-256 (`1d8a0b9d...`) survived `<power value="reset"/>` → Android → fresh EDL session & programmer upload |
| `Restore Persistence` | `VERIFIED_DEVICE` | Restored `rawdump` SHA-256 (`254bcc3f...`) and both GPTs survived a 2nd EDL restart through Android |
| `Full Device Restore` | `UNVERIFIED` | Partition flashing, `<erase>`, `<patch>`, repartitioning, and critical partition writes remain untested |
| `Independent Hardware EDL Entry` | `UNVERIFIED` | PCB test points on this Kon-Tiki 2 unit not physically tested; PBL fallback without `XBL`/`ABL` not induced |

---

## 1. Confirmed Facts

| Area | Finding | Status |
|---|---|---|
| Programmer provenance | `000cc0e100000000_7be49b72f9e43372_fhprg_bqx2_peek.bin` (`634,384` B, SHA-256 `b3e409558677f9b280fed7851e8cc66f0079ad78ef0b07519a3a98d86c14d41b`) has **MD5 `0f159e0b43ad95974e4ce507ee362aec`** (matches Renate's hash on MobileRead) and is byte-identical to `fhprg_asus_peek.bin` (Git blob `6461308d3c49f77dd87e9b0d628315b4b6203677`). All 13 ELF64 segment hashes in its MBN v5 hash table are valid. | `VERIFIED_SOURCE` |
| Relationship to `QC_SDM636.bin` | `mergen3107` historically reported using `QC_SDM636.bin` (`bkerler/edl#125`). The original file has never been recovered or compared against `fhprg_bqx2_peek.bin`; binary equivalence is **not** claimed. | `COMMUNITY_REPORTED` |
| Sahara identification | Captured without loading Firehose (`tools/recovery/sahara_id.py`): `Sahara v2` (min `1`), `cmd_packet_length=1024`, `HWID=0x000cc0e100000000` (`MSM_ID=0x000cc0e1` SDM636, `OEM_ID=0x0000`, `MODEL_ID=0x0000`), `PK_HASH=0x7be49b72f9e4337223ccb84d6eccca4e61ce16e3602ac2008cb18b75babe6d09` (default `secboot_sha2_root`), `SBL Version=0x00000000`, non-zero `Serial` (redacted). | `VERIFIED_DEVICE` |
| Firehose handshake & eMMC | Programmer accepted by PBL; `<nop value="ping" />` → `ACK` (`Binary build date: Feb  4 2018 @ 00:51:33`); `<configure MemoryName="eMMC" Verbose="0" .../>` → `ACK` (`TargetName=MSM8996`, `MaxPayloadSizeToTargetInBytes=32768`, `MaxPayloadSizeFromTargetInBytes=4096`); `<getstorageinfo>` → `total_blocks=61071360`, `block_size=512` (`31,268,536,320` B), `num_physical=4`, `manufacturer_id=21` (`0x15` Samsung), `prod_name=DX68MB`, `fw_version=9`. | `VERIFIED_DEVICE` |
| Cause of `STORAGE_READ_FAILURE` | 1) On Nova3 (`t=344195`, `LinuxReaderer`), legacy `edl --debugmode` sent `Verbose="True"`, failing `stringToNumber` (`NAK`), leaving `disk sector size` at `0`. 2) Attribute-less `<nop />` returns `NAK` (`Could not find '=' character`), and `<getstorageinfo>` before `<configure>` returns garbage (`0x14018be6` / `0x50`). | `VERIFIED_DEVICE` / `VERIFIED_SOURCE` |
| Live GPTs (LUN 0) | Read `gpt_main0.bin` (`LBA 0..33`, `17,408` B, SHA-256 `00a06830aa619458c164d634a89b2746f9a0d00b8a3cb5c2e87026d1c1c65478`) and `gpt_backup0.bin` (`LBA 61071327..61071359`, `16,896` B, SHA-256 `070991372b3e81311e7296e0cb8c65e5a27b00a3dbee96a5f7946601ecc14e09`). Both headers, CRCs, and all 48 partitions match `rawprogram0.xml` and M0 sysfs. PMBR uses `SizeInLBA = 0xFFFFFFFF`. | `VERIFIED_DEVICE` |
| Small partitions (`boot`, `recovery`, `vbmeta`) | Double reads of `boot` (`64 MiB`) and `recovery` (`64 MiB`) matched identically (`verify_backup.py pair`, ~16 MiB/s). Prefixes `boot[:12973352]` and `recovery[:19252524]` matched OTA `boot.img` and reconstructed `stock-recovery.img` byte-for-byte with `0x00` tails. Live `vbmeta` (`64 KiB`, `LBA 10485760`) is all `0x00`. | `VERIFIED_DEVICE` |
| Hardware `boot0`/`boot1` (LUN 1 / LUN 2) | Safe read-only queries (`getstorageinfo` + 8,192-sector reads) with no `EXT_CSD` changes and `LUN 3` blocked: `4,194,304` B each, 100% `0x00` bytes. | `VERIFIED_DEVICE` |
| Full user-area dump (`full-user-area`) | Read in `22m31s` (`61,071,360` sectors = `31,268,536,320` B). Verified against reference slices (`boot`/`recovery`/`vbmeta`), GPTs (`48` partitions), and valid `ext4` superblocks (`0xef53`) at `system` (`774,155` × 4 KiB blocks) and `vendor` (`201,594` × 4 KiB blocks). | `VERIFIED_DEVICE` |
| Interrupted read resume (`--resume`) | Simulated abort at 65,536/131,072 sectors of `boot` resumed and matched clean `boot` byte-for-byte (`cmp` exit 0). | `VERIFIED_DEVICE` |
| Bounded `<program>` Write & Local Restore | Disassembly of `fhprg_bqx2_peek.bin` (`0x14026a5c..0x14026a74`, `0x1402b738`) confirms the VIP flag clears to `0` at startup; `<program>` (`0x1402b400`) writes chunks `<= 32768` B with `ZlpAwareHost="1"`. Tested live on `LUN 0`, `LBA 10354688..10354695` (`4,096` B in `rawdump`): pattern write, diff across all `128 MiB` of `rawdump`, local restore, and persistence across two EDL restarts all passed. | `VERIFIED_DEVICE` / `VERIFIED_SOURCE` |
| Post-Sahara USB timing quirk | Immediately after `SAHARA_DONE_RSP`, sending `<nop />` reproducibly fails once with `USB write error: [Errno 110] Operation timed out` while Firehose initializes eMMC/USB RX in RAM. Waiting ~2 s and reconnecting with `--skip-sahara` / `<nop value="ping" />` succeeds cleanly. | `VERIFIED_DEVICE` |
| XBL / ABL EDL & key handlers (`13752` OTA) | `abl.elf` (`LinuxLoader.efi`) implements `BootIntoDload` (`0x1bf8`, key `0x02`/`0x08` + `PON Reason` bit 4 over `50..99` ticks) and `GetBootIntoModeRecovery` (`0x1de8`, 5 Power clicks). `xbl.elf` sets `DloadCookieAddr=0x01FD3000` (`0x10`) and skips `fedl` (`0x140324e4`) when charger type != `SDP_CHARGER`, explaining USB D+/GND cable failures. | `VERIFIED_SOURCE` |

---

## 2. Sources, Provenance & Artifact Checksums

### 2.1 Reference Sources
- `bkerler/edl` (audited at commit [`2ce7cf2`](https://github.com/bkerler/edl/tree/2ce7cf2d8e7767e0d7f1bba9b25905a5095f85c4)) and [issue #125](https://github.com/bkerler/edl/issues/125) (`mergen3107`, `edl_log_xml.zip`).
- `bkerler/Loaders` (pinned commit [`d204545`](https://github.com/bkerler/Loaders/tree/d204545de8cda512653ae286b73a364d1a4d0574)).
- Renate's ONYX loader reference: [`temblast.com/ref/onyxldr.htm`](https://temblast.com/ref/onyxldr.htm) (checked 2026-10-21 revision) and general Qualcomm loader catalog [`temblast.com/ref/loaders.htm`](https://www.temblast.com/ref/loaders.htm).
- MobileRead [`t=341084`](https://www.mobileread.com/forums/showthread.php?t=341084) (Kon-Tiki 2 EDL / `0f159e0b43ad95974e4ce507ee362aec`) and [`t=344195`](https://www.mobileread.com/forums/showthread.php?t=344195) (Nova3 `BOOX_M2_NOVA3_V10`, deep-flash failure, PCB pads, `STORAGE_READ_FAILURE`).
- Official ONYX BOOX Kon-Tiki 2 OTA [`update.upx`](https://onyx-boox.ru/files/kontiki2/update.upx) (`3.3.2-mc`, build `13752`).

### 2.2 Artifact Checksums
| Artifact | Size (B) | SHA-256 | Notes / MD5 |
|---|---:|---|---|
| `000cc0e100000000_7be49b72f9e43372_fhprg_bqx2_peek.bin` | `634,384` | `b3e409558677f9b280fed7851e8cc66f0079ad78ef0b07519a3a98d86c14d41b` | MD5 `0f159e0b43ad95974e4ce507ee362aec`; Git blob `6461308d3c49f77dd87e9b0d628315b4b6203677` |
| `edl_log_xml.zip` (issue `#125`) | `4,703` | `962117f44d1e0292e28ed9f5b8d795a2f032ae9f755c1d7e44d75145fdcd85dc` | Contains `edl_1.txt`, `edl_2.txt`, `rawprogram0.xml` |
| OTA `update.upx` (`13752`) | `1,933,152,345` | `c2216ff75e87e0534dfb160074b048c3a11d14f1a5a35aa78b087dd284769fe0` | MD5 `f9b52a4de1c7fad4c565a644b464ce11`, ETag `"6728a2b9-73399059"` |
| OTA `abl.elf` (`13752`) | `151,552` | `c473e4579a77aadd17a021dfc4144aea8e494c1fff592f72e6d5252a76b9e905` | Extracted from `update.upx` |
| OTA `LinuxLoader.efi` | `380,944` | `b41192e8b11ee004ff615668e663271a51b1b9625e1d049d44176e7087c17bd7` | LZMA FV decompressed from `abl.elf` (`0x3078`) |
| OTA `xbl.elf` (`13752`) | `2,564,105` | `dc7c0d728ba496f3f91f0cc155664123d3979bc42385c45b789c74948d16bf63` | ELF64, 16 PHDRs, Qualcomm `Generated Test Root CA` |
| OTA `boot.img` (`13752`) | `12,973,352` | `bfb6f6e53c33ca32d488510dde49cc7be3fd5b6cf6bb78e3ededebf21782c1be` | Matched live `boot[:12973352]` byte-for-byte |
| OTA `stock-recovery.img` (`13752`) | `19,252,524` | `151fbe43ba6c95f41c4d276704a692a8c778b91ced547d82840b7178945301bf` | Matched live `recovery[:19252524]` byte-for-byte |

### 2.3 Programmer Binary & Certificate Structure
- ELF64 AArch64, entry `0x140236c0`, `13` program headers (segment 1 at `0x1000..0x2ac8`: MBN v5 hash table + 256-byte `rsassaPss` signature + 3 X.509 certificates).
- Cert chain: `SecTools Test User` (`OU=01 0000000000000003 SW_ID`, `OU=02 000AC0E100000000 HW_ID`, `OU=03 0000000000000002 DEBUG`) → `WINGTECH Attestation CA` → `WINGTECH Root CA 1` (`OU=General Use Test Key (for testing 13 only)`, DER SHA-256 `cd47cd2fd76e812dd08329a201dcd6e9c26a2e12b4083dc513b7dfb4ae963f83`).
- Although the certificate names `HW_ID = 000AC0E100000000` (SDM630), the Kon-Tiki 2 PBL reports `OEM_ID=0x0000`, `MODEL_ID=0x0000`, and default `PK_HASH=7be49b72...`, so PBL accepts it into RAM.

---

## 3. Experimental Runs & Real Logs

### 3.1 Host Safety Architecture
Because `bkerler/edl` (`2ce7cf2`) includes full write/erase/poke capabilities (and its `edl gpt` command leaves file writes commented out in `firehose_client.py:247-255`), isolated host utilities were authored in [`tools/recovery/`](tools/recovery/):
- `sahara_id.py` — Sahara Command Mode only (`0x03`); never uploads a programmer.
- `firehose_ro.py` — Enforces `--expected-sha256`, blocks `LUN 3` (`RPMB`), and supports only `<nop>`, `<configure>`, `<getstorageinfo>`, and `<read>` with atomic `.state.json` + chunk `truncate()` for `--resume`.
- `firehose_wr_test.py` — Separate write-validation tool; `firehose_ro.py` remains strictly read-only. Locked to `LUN 0`, `LBA 10354688..10354695` (`8` sectors = `4,096` B), requires `--confirm-range 0:10354688:8`, and verifies both GPTs + full `128 MiB` `rawdump` before and after writes.
- `edl_backup.py` — Backup planner, free-space guard, resume runner, and `--reference-dir` verifier.

### 3.2 Sahara-Only Identification (`sahara_id.py --json`)
```json
{
  "sahara_version": 2,
  "sahara_version_supported": 1,
  "cmd_packet_length": 1024,
  "initial_mode": 0,
  "hwid_hex": "0x000cc0e100000000",
  "msm_id_hex": "0x000cc0e1",
  "msm_name": "SDM636",
  "oem_id_hex": "0x0000",
  "model_id_hex": "0x0000",
  "pk_hash_hex": "0x7be49b72f9e4337223ccb84d6eccca4e61ce16e3602ac2008cb18b75babe6d09",
  "pk_hash_raw_len": 96,
  "serial_hex": "REDACTED",
  "serial_sha256_prefix": "c8b9cf0591b75527",
  "sbl_version_hex": "0x00000000",
  "supported_exec_cmds": null,
  "notes": [
    "GET_CMD_ID_LIST unavailable: SAHARA_NAK_EXEC_CMD_UNSUPPORTED"
  ]
}
```
Sending `SAHARA_RESET_STATE_MACHINE_ID` (`0x13`) cleanly resets PBL's Sahara state machine and yields a fresh `SAHARA_HELLO_REQ`.

### 3.3 Firehose Read-Only Validation (`firehose_ro.py probe`)
```json
{
  "nop_logs": [
    "Binary build date: Feb  4 2018 @ 00:51:33 ",
    "fh.attrs.Verbose is set to 0",
    "Chip serial num: 0 (0x0)",
    "Supported Functions: program configure nop firmwarewrite patch setbootablestoragedrive ufs emmc power benchmark read getstorageinfo getsha256digest erase peek poke "
  ],
  "configure": {
    "target_name": "MSM8996",
    "memory_name": "eMMC",
    "version": "1",
    "max_payload_to_target": 32768,
    "max_payload_from_target": 4096,
    "max_xml_size": 4096,
    "sector_size": 512,
    "zlp_aware_host": 1
  },
  "storage_info": {
    "total_blocks": 61071360,
    "block_size": 512,
    "page_size": 512,
    "num_physical": 4,
    "manufacturer_id": 21,
    "serial_num": "REDACTED:2a036065ae2f",
    "fw_version": "9",
    "mem_type": "eMMC",
    "prod_name": "DX68MB"
  }
}
```

### 3.4 Small Partition & Resume Readback + Return to Android
- Double reads of `boot` (`64 MiB`, `4.13 s` / `4.07 s`) and `recovery` (`64 MiB`, `4.11 s` / `4.10 s`) passed `verify_backup.py pair`; tails after `boot.img` / `stock-recovery.img` lengths are `0x00`.
- `firehose_ro.py read-sectors --resume` interrupted at `65,536/131,072` sectors of `boot` produced a byte-identical image (`cmp` exit 0).
- `<power value="reset" />` returned `Inside handlePower() - Requested POWER_RESET` → `ACK`, restoring stock Android `18d1:4ee2` in ~26 s (`sys.boot_completed=1`, `ro.boot.verifiedbootstate=orange`, `13752`).

### 3.5 Controlled Write & Restore Validation (`firehose_wr_test.py`)
After confirming the private archive (`konos-kontiki2-edl-archive.tar`) was backed up off-host on Proton Drive, a bounded `<program>` validation ran inside the all-zero center of GPT partition #45 (`rawdump`, `LUN 0`, `LBA 10223616..10485759`, `262,144` sectors = `128 MiB`, `0x138000000..0x140000000`):

- **Target window:** `LUN 0`, `LBA 10354688..10354695` (`8` sectors = `4,096` B, byte range `5,301,600,256 .. 5,301,604,352` / `0x13c000000..0x13c001000`), buffered by `131,072` zero sectors (`64.0 MiB`) before and `131,064` zero sectors (`63.9961 MiB`) before `vbmeta` (`10485760`). Guard sectors checked: `10354680..10354687` and `10354696..10354703`.
- **Sequence & observed hashes (`state.json` → `post_restore_persistence_verified`):**
  1. **Pre-write (`preflight` + `write-test`):** Both GPTs valid (`primary` `00a06830...`, `backup` `07099137...`, 48 partitions); `rawdump_pre` (`134,217,728` B) all zeros, SHA-256 `254bcc3fc4f27172636df4bf32de9f107f620d559b20d760197e452b97453917`; target & guard sectors SHA-256 `ad7facb2586fc6e966c004d7d1d16b024f5805ff7cb47c7a85dabd8b48892ca7`.
  2. **Pattern `<program>`:** Wrote `4,096` B in 1 chunk (`Finished programming start_sector 10354696 and TotalSectorsToProgram 8`). Immediate readback matched pattern (`1d8a0b9d7323a78f821da45e27f3383a574dd2e7c9c42c596e27653efd403839`); full `rawdump_post_write` (`dc4ef7ec19f22bb0764dc27a9730b30ffce16380e9f163e01cd0f79d5d4282d0`) confirmed `rawdump_only_permitted_4096_changed=true`; both GPTs unchanged.
  3. **1st EDL restart (`<power value="reset"/>` → Android → `adb reboot edl`) & `verify-and-restore`:** Reconnect readback confirmed pattern persisted (`1d8a0b9d...`); restored original `4,096` zero bytes (`Finished programming start_sector 10354696 and TotalSectorsToProgram 8`); full `rawdump_post_restore` matched `rawdump_pre` byte-for-byte (`254bcc3f...`, `rawdump_byte_exact_restored=true`); both GPTs unchanged.
  4. **2nd EDL restart (`<power value="reset"/>` → Android → `adb reboot edl`) & `verify-post-restore`:** Full `rawdump_post_restore_reconnect` (`134,217,728` B) and both GPTs matched `rawdump_pre` and `gpt_pre` byte-for-byte (`254bcc3f...`). Returned cleanly to Android (`Kon_Tiki2`, build `13752`).
- **USB timing quirk:** Immediately after `SAHARA_DONE_RSP`, sending `<nop />` fails once with `USB write error: [Errno 110] Operation timed out` while Firehose finishes starting up. Waiting ~2 s and reconnecting with `--skip-sahara` (or probing `<nop value="ping" />` for `already_firehose`) resolves this reliably.
- **Power-loss caveat:** Resetting through Android + fresh Sahara upload proves non-volatile persistence across SoC resets and fresh Firehose RAM sessions, but on a battery-powered USB-connected device it does not isolate complete physical `VCC`/`VCCQ` rail loss on the eMMC chip.

---

## 4. Storage Regions Outside LUN 0 User Area

- **LUN 0 (`User Data Area`):** `61,071,360` × `512` B = `31,268,536,320` B (covered by `full-user-area`).
- **LUN 1 & LUN 2 (`boot0` / `boot1`):** `8,192` × `512` B = `4,194,304` B each; both read safely without modifying `EXT_CSD` and confirmed 100% `0x00` (XBL boots from GPT on LUN 0).
- **LUN 3 (`RPMB`, 4 MiB):** Replay Protected Memory Block; **never read, blocked in code, and non-clonable**.

---

## 5. Hardware EDL Entry & Remaining Risks

Detailed analysis of `xbl.elf` / `abl.elf` entry paths and Nova3 test-point guidance lives in [Hardware & Software EDL Entry](docs/edl-recovery/hardware-edl-entry.md).

**Remaining unverified items (`UNVERIFIED`):**
- **Full device unbrick (`Full Device Restore`):** Multi-partition flashing, `<erase>`, `<patch>`, GPT rewriting, and writing `xbl`, `abl`, `boot`, `recovery`, `persist`, or `modem*` have not been tested on hardware.
- **Exact Kon-Tiki 2 PCB test points (`Independent Hardware EDL Entry`):** Nova3 (`BOOX_M2_NOVA3_V10`, MobileRead `t=344195`) test pads near the corner screw worked for that board, but the Kon-Tiki 2 PCB has not been opened or tested.
- **Per-device unique partitions:** `onyxconfig`, `persist`, `modemst1/2`, `fsg/fsc`, `ddr`, `userdata` (`forceencrypt`), and `RPMB` are unit-specific.

**Safe recovery baseline:** Never modify `xbl`, `xblbak`, `abl`, or GPTs during normal development. Maintain an off-host private backup before any experimental flash work, wait ~2 s after `SAHARA_DONE_RSP` before issuing Firehose XML commands, and always validate reads/writes via full digest checks and post-reboot verification.
