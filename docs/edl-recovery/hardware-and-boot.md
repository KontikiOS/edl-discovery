# Hardware Specifications, Partition Layout & Boot Chain

Evidence tags follow KontikiOS rules: `VERIFIED_DEVICE` (observed directly on the physical Kon-Tiki 2 unit), `VERIFIED_SOURCE` (verified in source code, binaries, or signed OTA metadata), `COMMUNITY_REPORTED`, `INFERRED`, and `UNKNOWN`.

## 1. Hardware Specifications

| Subsystem | Observed Specification | Evidence |
|---|---|---|
| Model / Device | ONYX BOOX Kon-Tiki 2 (`ro.product.device=Kon_Tiki2`), firmware `3.3.2-mc` build `13752` (`ONYX/Kon_Tiki2/Kon_Tiki2:10/2024-10-30_09-16_3.3.2-mc_a370d79c6/13752:user/dev-keys`) | `VERIFIED_DEVICE` |
| SoC / Sahara ID | Qualcomm SDM636 (`MSM_ID=0x000cc0e1`, `HWID=0x000cc0e100000000`, `OEM_ID=0x0000`, `MODEL_ID=0x0000`, `PK_HASH=0x7be49b72f9e4337223ccb84d6eccca4e61ce16e3602ac2008cb18b75babe6d09`) | `VERIFIED_DEVICE` |
| Board / Platform | Nova3 platform family (`Nova3 V01` DT; capacitive touch without Wacom digitizer; unlike Nova3 which includes Wacom) | `VERIFIED_DEVICE` / `VERIFIED_SOURCE` |
| Fastboot Identity | `product=sdm660`, `unlocked=yes`, `secure=no`, `kernel=uefi`, `max-download-size=595230720` (`18d1:d00d`) | `VERIFIED_DEVICE` |
| eMMC Storage | Samsung `DX68MB`, `manufacturer_id=21` (`0x15`), `oemid=0x0100`, `fw_version=9`, non-removable, logical/physical sector `512` B, `num_physical=4` | `VERIFIED_DEVICE` |
| User Data Area (LUN 0) | `61,071,360` sectors × `512` B = `31,268,536,320` B (`~29.12 GiB`) | `VERIFIED_DEVICE` |
| Hardware Boot Areas (LUN 1 / LUN 2) | `8,192` sectors × `512` B = `4,194,304` B (`4.0 MiB`) each (`boot0`, `boot1`); both contain 100% `0x00` bytes on this unit | `VERIFIED_DEVICE` |
| RPMB (LUN 3) | `4 MiB` (`mmcblk0rpmb` in `/proc/partitions`); authenticated replay-protected area, **never read or modified** | `VERIFIED_DEVICE` (inventory only) |
| USB EDL Interface | `05c6:9008` (Qualcomm HS-USB QDLoader 9008 / `qcserial`), bulk endpoints `0x81` IN / `0x01` OUT (`512` B HS) | `VERIFIED_DEVICE` |

## 2. Partition Layout

`VERIFIED_DEVICE`: Live primary GPT (`gpt_main0.bin`, LBA `0..33`) and backup GPT (`gpt_backup0.bin`, LBA `61,071,327..61,071,359`) were read via Firehose. Both headers and entry arrays pass CRC-32 validation and match byte-for-byte.

- **Scheme:** A-only, non-dynamic (`48` unsuffixed partitions; `NumberOfPartitionEntries=48`, `SizeOfPartitionEntry=128`, primary entry array occupies LBAs `2..13`, total `14` sectors including PMBR and header).
- **Protective MBR quirk:** Sector 0 PMBR has partition type `0xEE`, start LBA `1`, and `SizeInLBA = 0xFFFFFFFF` (Qualcomm `ptool.py` factory convention even on 32 GB eMMC), rather than `61,071,359`.
- **Cross-verification:** All 48 `(name, start_sector, num_partition_sectors)` entries match 100% with M0 Android sysfs and the historical `rawprogram0.xml` attached to `bkerler/edl#125`.

### Key Partitions (LUN 0)

| # | Partition | Start LBA | Sectors (512 B) | Size | Notes |
|--:|---|--:|--:|--:|---|
| 1 | `xbl` | `131072` | `7168` | `3.5 MiB` | Primary XBL (do not modify) |
| 2 | `xblbak` | `138240` | `7168` | `3.5 MiB` | Backup XBL (do not modify) |
| 3–6 | `tz`, `rpm`, `hyp`, `pmic` | `145408..156671` | `11264` total | `5.5 MiB` | TrustZone / RPM / Hypervisor / PMIC |
| 7 | `fsg` | `156672` | `4096` | `2.0 MiB` | Modem golden backup (device-specific) |
| 8 | `boot` | `262144` | `131072` | `64.0 MiB` | Android boot image v0 (`12,973,352` B used + `0x00` tail) |
| 9 | `recovery` | `393216` | `131072` | `64.0 MiB` | Recovery image v0 (`19,252,524` B used + `0x00` tail) |
| 10 | `system` | `524288` | `6291456` | `3.0 GiB` | Android system ext4 + legacy dm-verity tree |
| 11 | `vendor` | `6815744` | `1638400` | `800.0 MiB` | Vendor ext4 + legacy dm-verity tree |
| 20 | `abl` | `9381888` | `2048` | `1.0 MiB` | Android Bootloader (`LinuxLoader.efi` LZMA FV) |
| 35–37 | `modemst1`, `modemst2`, `persist` | `9830424..9904151` | `73728` total | `36.0 MiB` | Radio calibration / persist (device-specific) |
| 46 | `vbmeta` | `10485760` | `128` | `64.0 KiB` | Observed **all `0x00`** on live build `13752` |
| 47 | `onyxconfig` | `10616832` | `65536` | `32.0 MiB` | Device-unique ONYX config |
| 48 | `userdata` | `10682368` | `50388959` | `~24.03 GiB` | Ends at LBA `61071326`; Android `forceencrypt=footer` |

Full 48-row partition layout is preserved in [`hw-discovery/docs/reverse-engineering/partition-layout.md`](https://github.com/KontikiOS/hw-discovery/blob/main/docs/reverse-engineering/partition-layout.md).

## 3. Boot Chain

```text
PBL (Qualcomm Mask ROM)                         [INFERRED; Sahara v2 verified]
  ├─► XBL / XBLBAK (LUN 0 GPT, not boot0/1)     [partitions & empty boot0/1 VERIFIED_DEVICE]
  │     └─► TZ, RPM, HYP, PMIC
  └─► ABL (abl -> LinuxLoader.efi, PE32+)       [OTA VERIFIED_SOURCE; fastboot VERIFIED_DEVICE]
        ├─► boot (v0, kernel+DTB, no ramdisk)   [live == OTA boot.img VERIFIED_DEVICE]
        ├─► recovery (v0, gzip cpio ramdisk)    [live == OTA stock-recovery.img VERIFIED_DEVICE]
        └─► Android 10 (legacy BootSignature v1 + legacy dm-verity; vbmeta = all 0x00)
```

- **Device State (`VERIFIED_DEVICE`):** `ro.boot.verifiedbootstate=orange`, `ro.boot.flash.locked=0`, `ro.boot.veritymode=enforcing`, `fastboot getvar unlocked` → `yes`, `secure` → `no`.
- **Legacy Verification (`VERIFIED_DEVICE` + `VERIFIED_SOURCE`):** Live `vbmeta` is `65,536` zero bytes. Both `boot` and `recovery` carry AOSP BootSignature v1 DER signatures (`/boot` and `/recovery` targets), not AVB2 footers. `system` and `vendor` use legacy dm-verity v0 (`wait,verify` in `vendor/etc/fstab.qcom`).
- **Firmware signing context (`VERIFIED_SOURCE` / `VERIFIED_DEVICE`):** `xbl.elf` in the official OTA is signed with Qualcomm's `Generated Test Root CA` (`General Use Test Key`), consistent with the device's Sahara `PK_HASH = 0x7be49b72f9e4337223ccb84d6eccca4e61ce16e3602ac2008cb18b75babe6d09` (`secboot_sha2_root`).
