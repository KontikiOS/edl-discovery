# KonOS — Отчёт об исследовании аварийного восстановления через Qualcomm EDL

**Устройство:** ONYX BOOX Kon-Tiki 2 (`Kon_Tiki2`, Qualcomm SDM636, плата семейства Nova3, eMMC Samsung `DX68MB`, прошивка `3.3.2-mc`, build `13752`).
**Ветка / worktree:** `edl-recovery-research` (создана от `ec86a1d` без изменения `main` и файлов kernel bring-up).

> [!IMPORTANT]
> **Граница подтверждения:** В рамках этого исследования проверены **только** Sahara-идентификация, загрузка Firehose в RAM, инициализация eMMC (`configure` / `getstorageinfo`), чтение GPT и разделов `vbmeta`/`boot`/`recovery`, возобновление чтения (`--resume`) и штатный возврат в Android через `<power value="reset"/>`.
> **Запись (`program`), стирание (`erase`), правка (`patch`) и реальное восстановление повреждённой flash через EDL НЕ выполнялись и НЕ подтверждены.**

## 1. Подтверждённые факты

| Область | Факт | Статус |
|---|---|---|
| Программатор | `000cc0e100000000_7be49b72f9e43372_fhprg_bqx2_peek.bin` (634 384 B, SHA-256 `b3e409558677f9b280fed7851e8cc66f0079ad78ef0b07519a3a98d86c14d41b`) имеет **MD5 `0f159e0b43ad95974e4ce507ee362aec`** — совпадает с хэшем Renate на MobileRead; побайтно равен `fhprg_asus_peek.bin` (Git blob `6461308d3c49f77dd87e9b0d628315b4b6203677`). Все 13 хэшей сегментов ELF64 в MBN v5 hash table валидны. | `VERIFIED_SOURCE` |
| Sahara на устройстве | Получены идентификаторы без загрузки Firehose (`tools/recovery/sahara_id.py`): `Sahara v2` (min `1`), `cmd_packet_length=1024`, `HWID=0x000cc0e100000000` (`MSM_ID=0x000cc0e1` SDM636, `OEM_ID=0x0000`, `MODEL_ID=0x0000`), `PK_HASH=0x7be49b72f9e4337223ccb84d6eccca4e61ce16e3602ac2008cb18b75babe6d09` (дефолтный `secboot_sha2_root`), `SBL Version=0x00000000`, `Serial` ненулевой (обезличен). | `VERIFIED_DEVICE` |
| Firehose handshake и eMMC | Программатор принят PBL, `nop value="ping"` → `ACK` (`Binary build date: Feb  4 2018 @ 00:51:33`), `configure MemoryName="eMMC"` → `ACK` (`TargetName=MSM8996`, `MaxPayloadSizeToTargetInBytes=32768`, `MaxPayloadSizeFromTargetInBytes=4096`), `getstorageinfo` → `total_blocks=61071360`, `block_size=512` (31 268 536 320 B), `num_physical=4`, `manufacturer_id=21` (`0x15` Samsung), `prod_name=DX68MB`, `fw_version=9`. | `VERIFIED_DEVICE` |
| Причина ошибки `STORAGE_READ_FAILURE` | 1) В `t=344195` (`LinuxReaderer`) старый `edl --debugmode` слал `Verbose="True"` в `<configure>`, получал `Call to stringToNumber failed on attribute 'Verbose' with value 'True'` → `NAK`, из-за чего `disk sector size` оставался `0`. 2) В данном бинарнике `<nop />` без атрибута даёт `NAK` (`Could not find '=' character`), а `getstorageinfo` до `configure` возвращает мусорные значения (`0x14018be6` / `0x50`). | `VERIFIED_DEVICE` / `VERIFIED_SOURCE` |
| Живая GPT (LUN 0) | Прочитаны `gpt_main0.bin` (LBA `0..33`, 17 408 B) и `gpt_backup0.bin` (LBA `61071327..61071359`, 16 896 B). Заголовок, массив из 48 записей и CRC обеих таблиц сходятся; все 48 разделов (имя, `start_sector`, `num_partition_sectors`) побайтно совпадают с историческим `rawprogram0.xml` и M0 sysfs. В PMBR Qualcomm задаёт `SizeInLBA = 0xFFFFFFFF` (учтено в `tools/recovery/verify_backup.py`). | `VERIFIED_DEVICE` |
| Малые разделы (`boot`, `recovery`, `vbmeta`) | Двойное чтение `boot` (64 MiB) и `recovery` (64 MiB) дало совпадающие SHA-256 (`verify_backup.py pair` пройден, ~16 MiB/s). Префиксы `boot[:12973352]` и `recovery[:19252524]` **побайтно совпали** с `boot.img` и реконструированным `stock-recovery.img` из официального OTA `13752`, хвосты до 64 MiB заполнены `0x00`. Живой `vbmeta` (64 KiB, LBA `10485760`) полностью заполнен `0x00` (подтверждает legacy dm-verity + BootSignature v1 без AVB2). | `VERIFIED_DEVICE` |
| Аппаратные `boot0`/`boot1` (LUN 1 / LUN 2) | Безопасный read-only опрос (`getstorageinfo` + полное чтение 8192 секторов) без изменения конфигурации eMMC (`EXT_CSD`) и без обращения к RPMB (LUN 3 заблокирован в коде): обе области по `4 194 304` B (4 MiB), содержат 0 ненулевых байтов (заполнены `0x00`). | `VERIFIED_DEVICE` |
| Полный дамп eMMC user area (`full-user-area`) | Выгружен целиком за `22m31s` (`61 071 360` секторов = `31 268 536 320` B). `edl_backup.py verify --reference-dir` подтвердил SHA-256, размер, CRC/согласованность обеих GPT (48 разделов), побайтное совпадение срезов `boot`, `recovery`, `vbmeta` с эталонными копиями, а также валидные ext4-суперблоки (`0xef53`) у `system` (LBA `524288`, `774 155` × 4 KiB) и `vendor` (LBA `6815744`, `201 594` × 4 KiB). | `VERIFIED_DEVICE` |
| Resume после прерывания | Тест `--resume` на `boot` (половина 65 536 секторов + дочитывание до 131 072) побайтно совпал (`cmp`) с эталонным чтением `boot`. Также усилено атомарной записью `.state.json` и `truncate()` недописанного чанка. | `VERIFIED_DEVICE` |
| Обработчики EDL/кнопок в XBL и ABL | В `abl.elf` (`LinuxLoader.efi`) найдены `BootIntoDload` (`0x1bf8`), `BootIntoFastboot` и `GetBootIntoModeRecovery` (`0x1de8`, 5-сегментная последовательность Power). В `xbl.elf` найдены `DloadCookieAddr=0x01FD3000` (`0x10`) и проверка `fedl` (`0x140324e4`), которая **пропускает** ветку при `DCP_CHARGER` / отличном от `SDP_CHARGER` типе, что объясняет отказы USB D+/GND кабелей на SDM636 Type-C. | `VERIFIED_SOURCE` |

## 2. Источники и контрольные суммы

### 2.1 Изученные источники
- GitHub `bkerler/edl` (ревизия `2ce7cf2d8e7767e0d7f1bba9b25905a5095f85c4`) и [issue #125](https://github.com/bkerler/edl/issues/125) (`mergen3107`, вложение `edl_log_xml.zip`).
- GitHub `bkerler/Loaders` (ревизия `d204545de8cda512653ae286b73a364d1a4d0574` и текущее дерево `main`).
- Таблица Renate: [temblast.com/ref/onyxldr.htm](https://temblast.com/ref/onyxldr.htm) (обновлена 2026-10-21; для `000cc0e1` SDM636 указан `000cc0e100000000_7be49b72f9e43372_fhprg_bqx2_peek.bin`).
- MobileRead [t=341084](https://www.mobileread.com/forums/showthread.php?t=341084) (посты `mergen3107` и `Renate` о Kon-Tiki 2, `0f159e0b43ad95974e4ce507ee362aec` и патче `show_progress` в `edl` 3.52).
- MobileRead [t=344195](https://www.mobileread.com/forums/showthread.php?t=344195) (посты `LinuxReaderer` и `Renate` о Nova3, `BOOX_M2_NOVA3_V10`, отказе EDL-кабеля, комбинации кнопок, двух тест-контактах у винта и ошибке `STORAGE_READ_FAILURE` при `--debugmode`).
- Официальный OTA Kon-Tiki 2 `update.upx` (`1 933 152 345` B, ETag `"6728a2b9-73399059"`, `3.3.2-mc`, build `13752`).

### 2.2 Контрольные суммы артефактов
| Файл | Размер, B | SHA-256 | MD5 / примечание |
|---|---:|---|---|
| `000cc0e100000000_7be49b72f9e43372_fhprg_bqx2_peek.bin` | 634 384 | `b3e409558677f9b280fed7851e8cc66f0079ad78ef0b07519a3a98d86c14d41b` | MD5 `0f159e0b43ad95974e4ce507ee362aec`; Git blob `6461308d3c49f77dd87e9b0d628315b4b6203677` |
| `edl_log_xml.zip` (архив из `#125`) | 4 703 (zip) | `962117f44d1e0292e28ed9f5b8d795a2f032ae9f755c1d7e44d75145fdcd85dc` | Содержит `edl_1.txt`, `edl_2.txt`, `rawprogram0.xml` |
| OTA `abl.elf` (`13752`) | 151 552 | `c473e4579a77aadd17a021dfc4144aea8e494c1fff592f72e6d5252a76b9e905` | Извлечён диапазонным чтением из `update.upx` |
| OTA `LinuxLoader.efi` (LZMA из `abl.elf`) | 380 944 | `b41192e8b11ee004ff615668e663271a51b1b9625e1d049d44176e7087c17bd7` | PE32+ AArch64 |
| OTA `xbl.elf` (`13752`) | 2 564 105 | `dc7c0d728ba496f3f91f0cc155664123d3979bc42385c45b789c74948d16bf63` | ELF64, 16 PHDRs, сертификат Qualcomm `Generated Test Root CA` |
| OTA `boot.img` (`13752`) | 12 973 352 | `bfb6f6e53c33ca32d488510dde49cc7be3fd5b6cf6bb78e3ededebf21782c1be` | Совпал с живым `boot[:12973352]` с eMMC |
| OTA `stock-recovery.img` (`13752`) | 19 252 524 | `151fbe43ba6c95f41c4d276704a692a8c778b91ced547d82840b7178945301bf` | Совпал с живым `recovery[:19252524]` с eMMC |

### 2.3 Анализ структуры программатора и сертификатов
- `000cc0e100000000_7be49b72f9e43372_fhprg_bqx2_peek.bin` — ELF64/AArch64, entry `0x140236c0`, 13 PHDRs (segment 1 по `0x1000..0x2ac8` — Qualcomm MBN v5 hash table + 256-байтная подпись + 3 DER X.509 сертификата `rsassaPss`).
- Цепочка сертификатов: `SecTools Test User` (`OU=01 0000000000000003 SW_ID`, `OU=02 000AC0E100000000 HW_ID`, `OU=03 0000000000000002 DEBUG`) → `WINGTECH Attestation CA` → `WINGTECH Root CA 1` (`OU=General Use Test Key (for testing 13 only)`, SHA-256 `cd47cd2fd76e812dd08329a201dcd6e9c26a2e12b4083dc513b7dfb4ae963f83`).
- Примечательно: в сертификате указан `HW_ID = 000AC0E100000000` (SDM630) и корень Wingtech (`cd47cd2f...`), а не `000CC0E1` / `7be49b72...`. PBL Kon-Tiki 2 принял этот бинарник, поскольку устройство имеет `OEM_ID=0x0000`, `MODEL_ID=0x0000` и дефолтный `PK_HASH=7be49b72...` (unfused test root / отключённая проверка OEM-ключа).
- В `bkerler/Loaders` идентичный бинарник также лежит под именем `qualcomm/factory/sdm630/000ac0e100000000_7be49b72f9e43372_fhprg_asus_peek.bin`.

## 3. Выполненные эксперименты и реальные логи

### 3.1 Аудит безопасности хост-инструмента
Проверка исходников `bkerler/edl` (`2ce7cf2`) показала:
- Команда `edl gpt` по-прежнему имеет закомментированные `write_handle.write(data)` в `firehose_client.py:247-255`.
- Клиент содержит полную логику записи/стирания/прошивки (`program`, `erase`, `patch`, `poke`, `rawxml`) и автовыбора программаторов.
- Чтобы гарантировать невозможность скрытой записи или автопрошивки, для тестирования написаны собственные строго read-only утилиты в [`tools/recovery/`](tools/recovery/):
  - [`sahara_id.py`](tools/recovery/sahara_id.py) — только `SAHARA_MODE_COMMAND`, без загрузки бинарников в RAM.
  - [`firehose_ro.py`](tools/recovery/firehose_ro.py) — проверяет обязательный `--expected-sha256` программатора и конструктивно умеет отправлять только `<nop value="ping" />`, `<configure ... />`, `<getstorageinfo ... />` и `<read ... />`. Блокирует доступ к `LUN 3` (RPMB), проверяет границы секторов, использует атомарный `.state.json` и усечение недописанного чанка (`truncate()`) при `--resume`.
  - [`edl_backup.py`](tools/recovery/edl_backup.py) — планирование профилей, проверка свободного места на диске, `--resume`, атомарная запись `manifest.json` и верификация `verify` (включая `--reference-dir` для сверки разделов внутри полного дампа).
  - Все 14 unit-тестов `python3 -m unittest discover -s tools/recovery -v` пройдены (`OK`).

### 3.2 Sahara-only идентификация (без Firehose)
После `adb -d reboot edl` устройство появилось на USB как `05c6:9008` (`/dev/bus/usb/003/065`, доступ ограничен группой `adbusers`, `MODE="0660"`). Реальный вывод `sahara_id.py --json`:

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

Для сброса автомата Sahara без перезагрузки устройства подтверждена команда `SAHARA_RESET_STATE_MACHINE_ID` (`0x13`), которая возвращает свежий 48-байтный `SAHARA_HELLO_REQ`.

### 3.3 Firehose read-only валидация
Реальный вывод `firehose_ro.py probe` (после Sahara upload `fhprg_bqx2_peek.bin`):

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

#### Сверка GPT и разделов
- `gpt_main0.bin` (`0..33`) и `gpt_backup0.bin` (`61071327..61071359`) содержат 48 разделов (`NumberOfPartitionEntries=48`, `SizeOfPartitionEntry=128`, первичная таблица занимает сектора `2..13`).
- `verify_backup.py gpt ... 61071360` → `Both GPTs agree; CRCs and M0 boot-chain extents valid; 48 partitions`.
- Все 48 `(name, start_sector, num_partition_sectors)` на 100% совпадают с `rawprogram0.xml` из `#125` и картой M0 из sysfs; размеры `boot` (`0x4000000`), `recovery` (`0x4000000`), `system` (`0xc0000000`), `vbmeta` (`0x10000`) совпадают с записями `fastboot` из M1.

#### Повторное чтение и структурная проверка малых разделов
| Раздел | Секторов | Время 1 / Время 2 | Результат `verify_backup.py` / структура |
|---|---:|---|---|
| `boot` (LBA `262144`) | 131 072 (64 MiB) | 4.13 s / 4.07 s | `pair` PASS; `header_version=0`, `page=4096`, `kernel=12965103` (gzip `1f8b` + DTB `300808` B). Префикс `[:12973352]` побайтно равен OTA `boot.img`; хвост `0x00`. |
| `recovery` (LBA `393216`) | 131 072 (64 MiB) | 4.11 s / 4.10 s | `pair` PASS; `header_version=0`, `page=4096`, `kernel=12965103`, `ramdisk=6277699` (gzip → cpio `070701`, 15 932 160 B, `TRAILER!!!`). Префикс `[:19252524]` побайтно равен OTA `stock-recovery.img`; хвост `0x00`. |
| `vbmeta` (LBA `10485760`) | 128 (64 KiB) | < 0.2 s × 2 | Два чтения совпали; весь раздел (65 536 B) заполнен `0x00` (отклоняется фильтром пустых захватов `verify_backup.py`, но согласуется с отсутствием AVB2 в OTA и `fstab.qcom`). |

### 3.4 Тест `--resume` и возврат в Android
- `firehose_ro.py read-sectors --resume` с имитацией обрыва на 65 536 секторах из 131 072 корректно дочитал остаток `boot` и дал побайтное совпадение (`cmp` exit 0) с непрерывным чтением.
- `edl_backup.py run --profile small-safe` и `edl_backup.py verify` успешно собрали и проверили `manifest.json` для 5 файлов и 48 разделов GPT.
- Возврат в штатный Android выполнен без записи во flash командой Firehose `<power value="reset"/>`:
  - `Inside handlePower() - Requested POWER_RESET` → `Issuing bsp_target_reset() after 1 seconds` → `ACK`.
  - Через ~26 с на USB вместо `05c6:9008` появилось штатное устройство `18d1:4ee2`.
  - ADB подтвердил `Kon_Tiki2`, `sys.boot_completed=1`, `ro.build.version.incremental=13752`, `ro.boot.verifiedbootstate=orange`, fingerprint `ONYX/Kon_Tiki2/Kon_Tiki2:10/2024-10-30_09-16_3.3.2-mc_a370d79c6/13752:user/dev-keys`.

## 4. Рабочие и нерабочие программаторы

| Кандидат / инструмент | Статус | Причина |
|---|---|---|
| `000cc0e100000000_7be49b72f9e43372_fhprg_bqx2_peek.bin` (`b3e40955...`, MD5 `0f159e0b43ad95974e4ce507ee362aec`) | **Рабочий для read-only** | Принимается PBL Kon-Tiki 2, успешно инициализирует eMMC `DX68MB` при `Verbose="0"` и `<nop value="ping" />`, читает GPT и разделы ~16 MiB/s. |
| `fhprg_asus_peek.bin` (из `bkerler/Loaders/qualcomm/factory/sdm630/`) | **Идентичен рабочему** | Тот же Git blob `6461308d...`. |
| `prog_emmc_ufs_firehose_Sdm636_ddr.elf` (сторонний универсальный) | **Нерабочий (по отчётам)** | `mergen3107` в `t=341084` сообщал о сбое / `Unknown mode`. Не загружался. |
| Loaders от Note Air 2 / UFS (`0014d0e1`, `001740e1`) | **Несовместимы** | Другие SoC (Kamorta) и UFS вместо eMMC. Не загружались. |
| `bkerler/edl --debugmode` (старые ревизии 2021-2022) | **Ложный отказ (`STORAGE_READ_FAILURE`)** | Отправлял `Verbose="True"` → `NAK` в `configure` → `disk sector size 0`. |

## 5. Воспроизводимая процедура чтения и резервного копирования

Все дампы и `manifest.json` хранятся **только приватно вне Git** (например, в зашифрованном томе или `artifacts/analysis/edl/private_dumps/`, права `0700`).

1. **Подготовка хоста:**
   - Проверить свободное место: минимум **35 GiB** для одной копии eMMC user area (`31 268 536 320` B) или **70 GiB** для двойного чтения с перекрёстной сверкой. Для `critical` (44 служебных/boot раздела без `system`/`vendor`/`cache`/`userdata`/`rawdump`) нужно **~515 MiB** + запас 2 GiB.
   - Убедиться, что права на `05c6:9008` не world-writable (например, `GROUP="adbusers", MODE="0660"`).
2. **Sahara-only проверка перед загрузкой программатора:**
   ```sh
   uv run --no-project --with pyusb python3 tools/recovery/sahara_id.py --json
   ```
   Ожидается `HWID=0x000cc0e100000000`, `PK_HASH=0x7be49b72f9e4337223ccb84d6eccca4e61ce16e3602ac2008cb18b75babe6d09`.
3. **Запуск резервного копирования с `--resume` и генерацией `manifest.json`:**
   ```sh
   LOADER=artifacts/analysis/edl/000cc0e100000000_7be49b72f9e43372f9e43372_fhprg_bqx2_peek.bin
   SHA=b3e409558677f9b280fed7851e8cc66f0079ad78ef0b07519a3a98d86c14d41b

   # Профиль critical (~515 MiB, без userdata) или full-user-area (~29.12 GiB):
   uv run --no-project --with pyusb python3 tools/recovery/edl_backup.py run \
     --loader "$LOADER" --expected-sha256 "$SHA" \
     --profile full-user-area --resume --out-dir /path/to/private-backup
   ```
   При USB-обрыве или таймауте: перезапустить ту же команду с `--resume` (если устройство сброшено в свежий EDL — утилита сама переподключит Sahara и продолжит с последнего завершённого чанка по `.state.json`).
4. **Проверка целостности:**
   ```sh
   python3 tools/recovery/edl_backup.py verify --backup-dir /path/to/private-backup
   ```
   Проверяет размеры, SHA-256 всех файлов по `manifest.json`, CRC и согласованность `gpt_main0.bin`/`gpt_backup0.bin`.

### Области, НЕ охватываемые дампом User Area (LUN 0)
`getstorageinfo` показывает `num_physical: 4` (стандартные физические области eMMC JEDEC):
1. **LUN 0 (User Data Area):** `61 071 360` × `512` B = `31 268 536 320` B — охватывается полным дампом.
2. **LUN 1 и LUN 2 (`boot0` / `boot1`):** аппаратные загрузочные разделы eMMC. На данном экземпляре безопасно опрошены и прочитаны (`probe --lun 1|2`, `read-sectors --lun 1|2 --start 0 --count 8192`) без изменения конфигурации eMMC (`EXT_CSD`): размер каждой области — ровно `8192` секторов (`4 194 304` B = 4 MiB), обе заполнены нулями (`0x00`, 0 ненулевых байтов), так как XBL на SDM636 загружается из разделов `xbl`/`xblbak` в GPT на LUN 0.
3. **LUN 3 (`RPMB`, 4 MiB по `/proc/partitions` M0):** защищённый Replay Protected Memory Block с аппаратным ключом аутентификации и монотонным счётчиком записи. **Не читался, в `firehose_ro.py` заблокирован на уровне кода и не клонируется** обычным дампом user area; перенос на другую eMMC невозможен.

## 6. Аппаратный вход в EDL

Отдельный компактный справочник с разделением подтверждённых способов и гипотез вынесен в [`docs/reverse-engineering/edl-hardware-entry.md`](docs/reverse-engineering/edl-hardware-entry.md).

### 6.1 Анализ XBL и ABL из официального OTA (`13752`)
1. **ABL (`abl.elf` → `LinuxLoader.efi`):**
   - `0x1bf8` (`GetBootIntoMode`): проверяет клавиши `ScanCode` `0x02`/`0x08` (у ONYX на этой плате отображается кнопка Home/Back) совместно с битом `PON Reason` (`w19` bit 4). Удержание в окне `50..99` тиков выставляет флаг `BootIntoDload` (`0x3538f`); удержание 100 тиков без bit 4 даёт `BootIntoFastboot` (`0x353b0`).
   - `0x1de8` (`GetBootIntoModeRecovery`): удержание кнопки Power (`>= 30` тиков), отпускание, затем 5 нажатий Power (`seg[0..4]`) → `BootIntoRecovery` (`0x354e7`).
   - **Ограничение:** ABL выполняется только после успешного запуска `XBL` и целостности раздела `abl`.
2. **XBL (`xbl.elf`):**
   - Конфиг `uefiplat.cfg` задаёт `SharedIMEMBaseAddr=0x146BF000`, `DloadCookieAddr=0x01FD3000`, `DloadCookieValue=0x10` (через этот cookie работает `adb reboot edl`).
   - Функция `fedl` (`0x140324e4`, флаг `[0x1407bb78]=1`) проверяет PMI/VBUS и тип зарядного устройства; переход разрешается при `SDP_CHARGER` (`0`), а при `DCP_CHARGER` (`3`) или `INVALID` (`8`) пропускается (`fedl, chgr_det_timeout`).
   - Проверки `KPDPWR_N` / `RESIN_N` относятся к контролю удержания питания; задокументированной комбинации кнопок для входа в EDL внутри `xbl.elf` не обнаружено.
3. **EDL deep-flash cable (USB D+ на GND):**
   - На Nova3 (`t=344195`, `post_message_4187133`) EDL-кабель **не сработал** ("tried the EDL cable with no luck"), что согласуется с логикой `fedl` в `xbl.elf` и USB Type-C / PM660 детекцией. Не является надёжным способом для Kon-Tiki 2.
4. **Независимый от ABL/XBL вход в EDL:**
   - **Автоматический fallback PBL:** при повреждении/отсутствии `xbl`/`xblbak` (или ошибке аутентификации XBL) ROM-загрузчик PBL сам переходит в Sahara `05c6:9008`.
   - **Аппаратный test point `FORCE_USB_BOOT`:** на родственнике `BOOX_M2_NOVA3_V10` (`t=344195`, `post_message_4187407`) замыкание пары контактных площадок у углового винта надёжно переводило устройство в `05c6:9008` при нерабочем recovery/boot.

### 6.2 Инструкция владельцу для разборки и поиска test points (НЕ проверено на данном экземпляре Kon-Tiki 2)

> [!WARNING]
> **Перед разборкой:** Стеклянная подложка E-Ink ED078KC2 крайне хрупкая на изгиб и скручивание. На фото ниже показана плата `BOOX_M2_NOVA3_V10` (Nova3); точная ревизия платы и расположение пятаков на вашем Kon-Tiki 2 могут отличаться (`UNKNOWN` без визуального осмотра). **Не замыкайте неизвестные контакты вслепую и не используйте голую перемычку без токоограничивающего резистора.**

1. **Подтверждённые исходные фотографии Nova3 (`LinuxReaderer`, MobileRead `t=344195`):**
   - Общий вид платы и шлейфов: [imgur.com/LrkZWeP](https://imgur.com/LrkZWeP), [imgur.com/N2wU1N0](https://imgur.com/N2wU1N0).
   - Зона контактных площадок у углового винта с маркировкой `BOOX_M2_NOVA3_V10`: [imgur.com/AV2ucJk](https://imgur.com/AV2ucJk).
   - Батарея и экраны: [imgur.com/gNFO4gj](https://imgur.com/gNFO4gj).
2. **Безопасная процедура (выполняется только владельцем при реальном hard-brick):**
   - Снимите заднюю крышку пластиковым медиатором без перегиба панели.
   - Отключите аккумулятор (если установлен разъём; на фото `gNFO4gj` видны также припаянные провода батареи — при несъёмной пайке будьте предельно осторожны и не замыкайте питание).
   - Сравните маркировку PCB с `BOOX_M2_NOVA3_V10` и сфотографируйте зону у углового винта (на `AV2ucJk` видны 3 квадратных + 2 квадратных и 2 круглых золочёных контакта у левого края).
   - Используйте резистор **100 Ω – 1 kΩ** (как рекомендовала Renate в `post_message_4187158`) при кратковременном замыкании пары тестовых контактов (или проверьте тестером, какой из них на `GND`, а какой подтянут к `1.8 V`).
   - Удерживая контакт, подключите USB-кабель к ПК (и при необходимости подайте питание/нажмите Power на 1–2 с); как только на хосте появится `05c6:9008`, разомкните контакты.

## 7. Непроверенные гипотезы и оставшиеся риски

- **Непроверенная запись и восстановление:** Ни `program`, ни `erase`, ни `patch` через `fhprg_bqx2_peek.bin` не проверялись. Неизвестно, не блокирует ли конкретный программатор запись отдельных разделов (`xbl`, `modem`, `persist`), требует ли VIP-таблиц при записи или не зависает ли на длинных операциях `program`.
- **Точные тест-поинты Kon-Tiki 2:** На фото `BOOX_M2_NOVA3_V10` два круглых/квадратных контакта у винта сработали у автора Nova3, но точная пара именно на плате Kon-Tiki 2 (`Nova3 V01` в DT) не подтверждена.
- **Тайминги кнопочного входа в EDL:** В `abl.elf` логика `BootIntoDload` зависит от `PON Reason` bit 4 и окна `50..99` тиков кнопки Home/Back — точный физический тайминг и поведение на живом Kon-Tiki 2 не проверялись.
- **Переносимость полных дампов:** Разделы `onyxconfig`, `persist`, `modemst1/2`, `fsg/fsc`, `ddr`, `userdata` (forceencrypt) и `RPMB` привязаны к конкретному экземпляру.

## 8. Безопасный план дальнейшего восстановления

1. **Обязательно до любых рискованных экспериментов:** снять через `edl_backup.py run --profile critical` резервную копию всех 44 не-пользовательских разделов + обеих GPT в приватное хранилище вне Git (и при наличии ≥ 70 GiB места — двойной полный дамп `full-user-area` с `verify`).
2. **Не модифицировать `xbl`, `xblbak`, `abl`, GPT, `rpm`/`tz`/`hyp`/`pmic`, `modem*`, `fsg`/`fsc`, `persist`, `onyxconfig`:** пока `xbl` и `abl` целы, быстрый возврат возможен через `fastboot boot`, штатное recovery или `adb reboot edl`.
3. **Запись через EDL испытывать только при реальной необходимости восстановления** (и желательно сначала на стенде/запасном разделе типа `rawdump` или малого некритичного тест-образа с немедленным readback + SHA-256 сверкой), никогда не прошивать XBL/ABL без полного проверенного бэкапа и согласия владельца.
