# KontikiOS — `edl-discovery`

Исследование и инструменты аварийного восстановления (Qualcomm Sahara / Firehose EDL `05c6:9008`) для **ONYX BOOX Kon-Tiki 2** (`Kon_Tiki2`, SDM636, Samsung `DX68MB` eMMC, stock `3.3.2-mc` build `13752`).

- [Отчёт об исследовании EDL (RU)](EDL_RECOVERY_REPORT.md)
- [English Documentation Index](docs/edl-recovery/README.md)
- [Hardware & Software EDL Entry](docs/reverse-engineering/edl-hardware-entry.md)
- [Verified Firehose, Quirks & Write/Restore Validation](docs/edl-recovery/firehose-and-protocol.md)
- [Read-Only Backup & Verification](docs/edl-recovery/backup-and-verification.md)
- [Original Sources & Checksums](docs/edl-recovery/sources-and-checksums.md)

## Статус проверки (`Kon_Tiki2`, build `13752`)

- `EDL Read`: `VERIFIED_DEVICE`
- `EDL Write`: `VERIFIED_DEVICE` (ограниченная запись `4096` B в центр `rawdump`)
- `EDL Local Restore`: `VERIFIED_DEVICE`
- `Write Persistence`: `VERIFIED_DEVICE`
- `Restore Persistence`: `VERIFIED_DEVICE`
- `Full Device Restore`: `UNVERIFIED`
- `Independent Hardware EDL Entry`: `UNVERIFIED`

## Утилиты (`tools/recovery/`)

- `sahara_id.py` — Sahara-only идентификация (`HWID`, `PK_HASH`, версия Sahara) без загрузки Firehose.
- `firehose_ro.py` — строго read-only клиент Firehose (`nop`, `configure`, `getstorageinfo`, `read` с `--resume`).
- `edl_backup.py` / `verify_backup.py` — планирование профилей, резервное копирование с `--resume` и верификация GPT/SHA-256/структуры.
- `firehose_wr_test.py` — отдельная утилита для контролируемой валидации записи/восстановления (`LUN 0`, `LBA 10354688..10354695`, `rawdump`).
- `fetch_artifacts.py` — получение сторонних бинарников (`LICENSE_RESTRICTED` не включаются в Git) с проверкой MD5/SHA-256.
- `build_proton_archive.py` / `audit_public_privacy.py` — сборка приватного архива и аудит приватности.

```sh
python3 -m unittest discover -s tools/recovery -v
```

Часть организации [KontikiOS](https://github.com/KontikiOS): [`kontikios`](https://github.com/KontikiOS/kontikios) · [`hw-discovery`](https://github.com/KontikiOS/hw-discovery) · [`kernel`](https://github.com/KontikiOS/kernel).
