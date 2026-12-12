# Verified Firehose Compatibility, Protocol Quirks & Troubleshooting

## 1. Verified Firehose Compatibility

### Working Programmer (`VERIFIED_DEVICE` for Read-Only & Bounded 4 KiB `<program>`)
- **Filename:** `000cc0e100000000_7be49b72f9e43372_fhprg_bqx2_peek.bin`
- **Historical aliases & `QC_SDM636.bin` distinction:**
  - `qualcomm/factory/sdm630/000ac0e100000000_7be49b72f9e43372_fhprg_asus_peek.bin` (byte-identical Git blob `6461308d3c49f77dd87e9b0d628315b4b6203677` in `bkerler/Loaders`)
  - **`QC_SDM636.bin` (historical context):** Used by `mergen3107` in `bkerler/edl#125` and MobileRead `t=341084`; **the original `QC_SDM636.bin` bytes/hashes have never been recovered or compared against `fhprg_bqx2_peek.bin`**, so binary equivalence is **not** claimed. `fhprg_bqx2_peek.bin` is our experimentally verified working alternative.
- **Size:** `634,384` bytes
- **MD5:** `0f159e0b43ad95974e4ce507ee362aec` (exact match to Renate's published hash on MobileRead `t=341084` / `t=344195`)
- **SHA-256:** `b3e409558677f9b280fed7851e8cc66f0079ad78ef0b07519a3a98d86c14d41b`
- **Internal Firehose build date:** `Feb  4 2018 @ 00:51:33` (`TargetName=MSM8996` hardcoded)

#### Binary & Certificate Structure (`VERIFIED_SOURCE`)
- **Format:** ELF64 AArch64, entry `0x140236c0`, `13` program headers (`PT_LOAD` segments loaded at `0x14015000..0x146b2000` and `0x85e10000..0x85e28000`).
- **MBN v5 hash segment (`0x1000..0x2ac8`):** All 13 program header SHA-256 digests match the MBN hash table.
- **Certificate chain (`rsassaPss`):**
  1. Leaf: `CN=SecTools Test User`, `OU=01 0000000000000003 SW_ID`, `OU=02 000AC0E100000000 HW_ID` (SDM630), `OU=03 0000000000000002 DEBUG`
  2. Intermediate: `CN=WINGTECH Attestation CA`
  3. Root CA: `CN=WINGTECH Root CA 1`, `OU=General Use Test Key (for testing 13 only)`, DER SHA-256 `cd47cd2fd76e812dd08329a201dcd6e9c26a2e12b4083dc513b7dfb4ae963f83`.
- **Why it runs on Kon-Tiki 2:** Although the embedded cert specifies SDM630 (`000AC0E1`) and Wingtech's test CA rather than `000CC0E1` / `7be49b72...`, the Kon-Tiki 2 PBL reports `OEM_ID=0x0000`, `MODEL_ID=0x0000`, and Qualcomm's default `secboot_sha2_root` (`7be49b72...`) and accepts the programmer into RAM.
- **Write support status:** `EDL Write`, `EDL Local Restore`, `Write Persistence`, and `Restore Persistence` are **`VERIFIED_DEVICE`** for a bounded `4,096`-byte `<program>` range (`LUN 0`, `LBA 10354688..10354695` inside `rawdump`); static disassembly (`0x14026a5c..0x14026a74`, `0x1402b738`) confirms the VIP validation flag is cleared (`0`) at startup so `<program>` writes raw chunks without digest tables. `Full Device Restore` (`<erase>`, `<patch>`, repartition, and critical partitions) remains **`UNVERIFIED`**. Only `nop`, `configure`, `getstorageinfo`, `read`, bounded `<program>`, and `<power value="reset"/>` were tested.

### Non-Working / Incompatible Loaders
| Loader | Status | Reason |
|---|---|---|
| `prog_emmc_ufs_firehose_Sdm636_ddr.elf` | `COMMUNITY_REPORTED` failure | Reported failing / `Unknown mode` by `mergen3107` (`t=341084`). Not uploaded. |
| Note Air 2 / UFS loaders (`0014d0e1`, `001740e1`) | Incompatible | Different SoC (`SM_KAMORTA`) and UFS instead of eMMC. Not uploaded. |

## 2. Sahara and Firehose Protocol Quirks (`VERIFIED_DEVICE`)

1. **Sahara state-machine reset (`0x13`):**
   - After Sahara Command Mode (`SAHARA_MODE_COMMAND = 0x03`) finishes, sending `SAHARA_SWITCH_MODE(0x03)` can leave a 16-byte response / stalled state on the next connection.
   - Sending `SAHARA_RESET_STATE_MACHINE_ID` (`0x13`, 8 bytes `<II`) cleanly resets PBL's Sahara state machine and immediately yields a fresh 48-byte `SAHARA_HELLO_REQ`.
2. **Firehose `<nop />` without attributes is rejected (`NAK`):**
   - Sending `<?xml version="1.0" ?><data><nop /></data>` causes this Feb 2018 Firehose parser to return:
     `XML not formed correctly. Could not find '=' character` → `NAK`.
   - Sending `<?xml version="1.0" ?><data><nop value="ping" /></data>` succeeds (`ACK`) and emits the banner (`Binary build date`, `Supported Functions`).
3. **`getstorageinfo` before `configure` returns uninitialized garbage:**
   - Calling `<getstorageinfo>` before `<configure MemoryName="eMMC" .../>` returns invalid values (`Device Total Logical Blocks: 0x14018be6`, `Device Block Size in Bytes: 0x50`) or `HANDLE_STORAGE_INFO_FAILURE`.
   - Calling `<configure MemoryName="eMMC" .../>` first initializes SDCC/eMMC and causes `<getstorageinfo>` to return valid JSON (`total_blocks: 61071360`, `block_size: 512`, `prod_name: "DX68MB"`).
4. **Root cause of `STORAGE_READ_FAILURE` (`disk sector size 0`) in MobileRead `t=344195`:**
   - Historical `bkerler/edl` v3.53 with `--debugmode` injected `Verbose="True"` into `<configure>`.
   - The programmer replied `Call to stringToNumber failed on attribute 'Verbose' with value 'True'` → `AssignAttribute failed` → `NAK`.
   - Because `<configure>` failed, `disk sector size` remained `0`. Subsequent `<read SECTOR_SIZE_IN_BYTES="512" .../>` failed with `Attribute 'SECTOR_SIZE_IN_BYTES'=512 must be equal to disk sector size 0` and `ERROR 4: Line 2226: STORAGE_READ_FAILURE`.
   - Fix: pass numeric `Verbose="0"` (done in `tools/recovery/firehose_ro.py` and newer `bkerler/edl`).
5. **Payload negotiation (`MaxPayloadSizeToTargetInBytes`):**
   - Requesting `1048576` receives `NAK` with `MaxPayloadSizeToTargetInBytesSupported="32768"`; retrying `<configure>` with `32768` returns `ACK`.
6. **`bkerler/edl` (`2ce7cf2`) `gpt` subcommand bug (`VERIFIED_SOURCE`):**
   - In `edlclient/Library/firehose_client.py` lines 247–255, `write_handle.write(data)` is commented out, so `edl gpt` prints `Dumped` without saving `gpt_main0.bin` or `gpt_backup0.bin`. Use `tools/recovery/firehose_ro.py read-gpt` or `tools/recovery/edl_backup.py`.
7. **Post-Sahara startup USB timing quirk & reconnect procedure (`VERIFIED_DEVICE`):**
   - On every fresh EDL session immediately after `sahara_upload_programmer` completes `SAHARA_DONE_RSP`, sending `<nop value="ping" />` right away reproducibly fails with `USB write error: [Errno 110] Operation timed out` while `fhprg_bqx2_peek.bin` finishes initializing eMMC/USB RX buffers in RAM.
   - **Correct reconnect procedure:** Wait **~2 s** after `SAHARA_DONE_RSP` (or if `[Errno 110]` occurs, reconnect without re-uploading the ELF using `--skip-sahara` / probing `<nop value="ping" />` for `already_firehose`). Repeated Sahara uploads against an already running Firehose target will time out waiting for `SAHARA_HELLO_REQ`.

## 3. Bounded Write & Restore Validation (`VERIFIED_DEVICE`)

Validated with the separate, range-locked [`tools/recovery/firehose_wr_test.py`](../../tools/recovery/firehose_wr_test.py) harness (`firehose_ro.py` remains strictly read-only) on `LUN 0`, `LBA 10354688..10354695` (`8` sectors = `4,096` B, `0x13c000000..0x13c001000`) in the all-zero center of `rawdump` (`10223616..10485759`, `128 MiB`):

1. **Pre-write baseline (`rawdump_pre` + both GPTs):** Primary (`00a06830...`) and backup (`07099137...`) GPT CRC-32 verified (`48` partitions); full `rawdump` (`134,217,728` B) all `0x00` (`SHA-256: 254bcc3f...`), target & 8-sector guards (`ad7facb2...`).
2. **`write-test`:** Single `<program>` transaction (`4,096` B, `1` chunk, `ZlpAwareHost="1"`) logged `Finished programming start_sector 10354696 and TotalSectorsToProgram 8`. Immediate readback matched pattern (`1d8a0b9d...`), full `rawdump_post_write` (`dc4ef7ec...`) confirmed **only** the permitted `4,096` B changed (`rawdump_only_permitted_4096_changed=true`), and both GPTs stayed unchanged.
3. **1st EDL restart (`verify-and-restore`):** Cycled `<power value="reset"/>` → booted stock Android → `adb reboot edl` → fresh Sahara upload. Pattern persisted (`1d8a0b9d...`); restored original `4,096` B via `<program>`; full `rawdump_post_restore` matched `rawdump_pre` byte-for-byte (`254bcc3f...`); primary/backup GPT CRCs & hashes unchanged.
4. **2nd EDL restart (`verify-post-restore`):** Cycled `<power value="reset"/>` → booted stock Android → `adb reboot edl` → fresh Sahara upload + `--skip-sahara` reconnect. Confirmed byte-exact match of all `134,217,728` B of `rawdump` (`254bcc3f...`) and unchanged both GPTs, then cleanly returned to Android (`Kon_Tiki2`, build `13752`).

> [!NOTE]
> Cycling `<power value="reset"/>` → Android → `adb reboot edl` proves persistence across full SoC resets and fresh Sahara/Firehose RAM sessions, though rebooting with attached battery/USB does not by itself isolate a complete physical `VCC`/`VCCQ` power rail cut to eMMC.

## 4. Known Issues and Troubleshooting

| Symptom | Cause | Resolution |
|---|---|---|
| `Permission denied` on `05c6:9008` (`/dev/bus/usb/...`) | Default root-only USB device node + `qcserial` bound to `/dev/ttyUSB0` (`uucp`) | Add scoped udev rule (`GROUP="adbusers", MODE="0660"`, **never `0666`**), reload/trigger udev; `PyUSBTransport` automatically detaches `qcserial`. |
| `USB write error: [Errno 110] Operation timed out` right after Sahara upload | `fhprg_bqx2_peek.bin` just started via `SAHARA_DONE_RSP` and has not yet armed its Firehose bulk-OUT XML receiver | Wait ~2 s and reconnect with `--skip-sahara` (or probe `<nop value="ping" />` for `already_firehose`) without rebooting or re-uploading the ELF. |
| `Timed out waiting for SAHARA_HELLO_REQ` | Device is already in Firehose mode, or prior Sahara command session left state machine waiting | Probe with `<nop value="ping" />` first; if no XML response, send `CMD_RESET_STATE_MACHINE` (`0x13`). If still unresponsive, hold Power ~20 s to hard-reset to Android and re-enter EDL. |
| USB `05c6:900e` instead of `05c6:9008` | Device is in memory-dump/diagnostic mode (e.g., after kernel crash), not Sahara EDL | Firehose cannot load into `900e`. Hold Power ~20 s, wait a few seconds, press Power ~3 s to return to Android. |
| `verify_backup.py` rejects `vbmeta` with `contains only 0x00` | Live `vbmeta` partition on build `13752` is actually all zeros (`65,536` × `0x00`) | Expected on this stock build; use `edl_backup.py verify` for full manifest verification and `verify_backup.py pair` for `boot`/`recovery`. |
