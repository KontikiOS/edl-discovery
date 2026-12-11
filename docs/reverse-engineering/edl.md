# Восстановление и Qualcomm EDL — только исследование

**M1: NO-GO для отправки programmer.** Вход в USB/EDL `05c6:9008`
и возврат в Android проверены без programmer. Стоковый RAM boot и
возврат из штатного recovery тоже проверены. Чтение реальной GPT, repeat-read
и восстановление повреждённой flash не проверены. См. [журнал M1](../milestones/M1-report.md).

**VERIFIED_SOURCE**: [bkerler/edl](https://github.com/bkerler/edl) реализует
Sahara/Firehose, чтение partition table, разделов, диапазонов и eMMC user area.
EDL обычно `05c6:9008`; `900e` — не то же самое (см. [Note Air 1](../research/external-projects.md)).
PBL/ROM принимает programmer по собственной политике; совпадение SDM636 и
eMMC не доказывает совместимость. Нужны происхождение, хэш, идентификация
chip/OEM key из протокола, профиль eMMC/DDR и pass короткого повторяемого чтения.
M0 не подключался к EDL и не отправлял loader.

| Конкретный результат | Статус |
|---|---|
| [Issue bkerler #125](https://github.com/bkerler/edl/issues/125#issue-969625510), [отчёт после исправления progress](https://github.com/bkerler/edl/issues/125#issuecomment-898057184), август 2021 | **COMMUNITY_REPORTED**: приложен лог начала чтения `boot` на Kon‑Tiki 2; о дальнейшей работе команд сообщил автор. `QC_SDM636.bin` — локальное имя копии из `Loaders`; точные байты и восстановление не подтверждены. |
| [Magisk на Kon‑Tiki 2](https://www.mobileread.com/forums/showpost.php?p=4144874) | **COMMUNITY_REPORTED**: историческое получение Magisk root одним владельцем, не воспроизведено на сборке 3.3.2‑mc. Эксплойты, изменение root и прошивка в M0 исключены. |
| [Штатный recovery](https://www.mobileread.com/forums/showpost.php?p=4145814), [recovery ramdisk](https://www.mobileread.com/forums/showpost.php?p=4145884), [fastboot caveat](https://www.mobileread.com/forums/showpost.php?p=4146072) | **COMMUNITY_REPORTED**: recovery доступен без ПК на экземпляре автора; не равно stock restore из повреждённой boot chain, не подтверждает RAM boot. |
| Note Air 1 Firehose | **COMMUNITY_REPORTED**: документация фиксирует SDM636 `000cc0e100000000`, loader семейства `…7be49b72f9e43372…bqx2_peek`, тест обычного OEM eMMC programmer зависал на GPT. **UNKNOWN**: приемлемость обоих у Kon‑Tiki 2. Сравнение идентификаторов — не разрешение запускать debug loaders. |
| Полное восстановление Kon‑Tiki 2, test points, hardware EDL без работающего ABL | **UNKNOWN**. У GlassineOS упомянут отдельный cold-boot cable путь для Note Air 1; не переносить и не экспериментировать с замыканиями, короткими проводами или разборкой. Нужна инструкция сервисного центра или документированная ревизия. |

**INFERRED**: 31.27 GB user area (включая обе GPT при подтверждении) потенциально
читается через проверенный loader, если политика PBL допускает чтение. Boot
areas требуют отдельной проверки. RPMB с аутентификацией и счётчиком не
универсально экспортируется/восстанавливается; also secure storage, fuses
и единичные данные могут исключить побайтовое клонирование.

**INFERRED**, условия M1: сначала подтверждение native exit/recovery без
записи; раздельная проверка GPT read и повторного чтения малого
неперсонального раздела; офлайн CRC/hash/manifest с геометрией; только затем,
по разрешению, владельческий зашифрованный backup. Полный дамп содержит
книги, учетные данные и калибровки: хранить его вне KonOS, без публикации и
без анализа личных областей. Опасности: неверные offsets/sector size,
другой storage variant, подписанные ступени, антиоткат, отключение питания,
несовпадающий radio/NVM; из-за ошибки восстановление через EDL может стать
единственным шансом или оказаться недоступным. Известного проверенного
восстановления нашего экземпляра нет.

## Хост и план точного чтения

- **VERIFIED_SOURCE:** локально checkout `bkerler/edl`
  [`2ce7cf2d8e7767e0d7f1bba9b25905a5095f85c4`](https://github.com/bkerler/edl/tree/2ce7cf2d8e7767e0d7f1bba9b25905a5095f85c4)
  без submodules. В каталоге исходников выполнен `uv sync --locked
  --no-install-project`, `.venv/bin/python edl.py --help` вышел 0
  (предупреждения `docopt` на Python 3.14); нет теста с EDL USB.
  Не устанавливался глобальный udev rule. Проверить права реального 9008
  при появлении; не расширять доступ до world-writable.
- **VERIFIED_SOURCE:** в этой ревизии ветка `gpt` в
  [`firehose_client.py`](https://github.com/bkerler/edl/blob/2ce7cf2d8e7767e0d7f1bba9b25905a5095f85c4/edlclient/Library/firehose_client.py#L230-L259)
  печатает `Dumped`, хотя обе записи файлов закомментированы. Не считать
  сообщение доказательством дампа. Для будущей read-only проверки выбирать
  отдельные `rs` диапазоны eMMC user area (LUN 0 после проверки геометрии),
  проверять размер и CRC; не доверять одному exit code. Не включать
  автоподбор loader, raw XML, peek/poke или auth bypass.
- **VERIFIED_DEVICE:** M1 прочитал через ADB `mmcblk0/size=61071360` и
  `queue/logical_block_size=512`. После подтверждения той же геометрии
  независимым EDL-чтением кандидаты на GPT-срезы: LBA `0` + 34 сектора
  (включая PMBR) и `61071327` + 33 сектора. При расхождении геометрии или
  выходе массива GPT за эти срезы — остановиться, а не расширять чтение.
- **Владелец согласовал объём, не переход в EDL:** GPT-срезы и только `boot`,
  `recovery`, `vbmeta` (около 128 MiB на комплект). Сначала два чтения
  `vbmeta` (64 KiB); затем независимые повторные чтения `boot` и `recovery`
  (по 64 MiB). Офлайн `tools/recovery/verify_backup.py gpt MAIN BACKUP
  61071360` сверяет CRC обоих заголовков и массивов, их согласованность,
  ненулевые уникальные GUID разделов и размеры/смещения allowlist с M0
  (GUID не выводятся). `pair PART A B`
  требует два файла точного размера и одинаковый SHA-256; полностью
  нулевые или полностью `0xff` файлы не подтверждают пригодность бэкапа. Прочитанные
  файлы и manifests хранить приватно; хэши дампов не публиковать.
- **Полный eMMC user-area архив — отдельный объём:** ровно
  31 268 536 320 B (~29.12 GiB); резерв не менее 35 GB на одну копию,
  ~70 GB для двух с проверкой. Включает пользовательские, калибровочные и
  служебные данные, поэтому только владельческий архив вне Git на
  зашифрованном носителе, без анализа содержимого агентом. Не читать eMMC
  boot areas или RPMB в этом этапе. Без подтверждённого LUN 0, точной длины,
  обеих GPT, локального SHA-256 и проверяемого повторного чтения архив нельзя
  считать пригодным для восстановления. Не генерировать скрипты записи.

## Публичный поиск programmer и возврата (2026-12-11)

- **VERIFIED_SOURCE:** последняя ревизия `bkerler/edl` перед публикацией
  #125, [`01f84bf`](https://github.com/bkerler/edl/tree/01f84bf99a21ba4d378e17444a1dba7f7edb0c49), указывает на `Loaders` `d204545de8cda512653ae286b73a364d1a4d0574`.
  В полном дереве того pin по `sdm636|000cc0e1|bqx2` найден ровно один
  [файл](https://github.com/bkerler/Loaders/blob/d204545de8cda512653ae286b73a364d1a4d0574/qualcomm/factory/sdm636/000cc0e100000000_7be49b72f9e43372_fhprg_bqx2_peek.bin).
  Копия в игнорируемом `artifacts/analysis/m1/loader-research/` побайтно
  совпала с [Git blob `6461308…`](https://api.github.com/repos/bkerler/Loaders/git/blobs/6461308d3c49f77dd87e9b0d628315b4b6203677):
  634384 B, SHA-256
  `b3e409558677f9b280fed7851e8cc66f0079ad78ef0b07519a3a98d86c14d41b`.
- **INFERRED:** это кандидат на исторический `QC_SDM636.bin`, не установленное
  совпадение. Автор сообщает о переименованной копии из `Loaders`, без
  точного пути/пина; в логах нет длины и SHA-256 файла, `HWID` и `PK_HASH` скрыты.
  [Таблица Renate](https://www.temblast.com/ref/onyxldr.htm) указывает тот же
  путь для других BOOX SDM636, но Kon‑Tiki 2 там не назван.
- **VERIFIED_SOURCE:** `readelf -h` определяет кандидат как ELF64/AArch64;
  в печатных ASCII-строках (`strings -a -n 3`) есть `MSM8996`, `SDM636`,
  `eMMC`, `configure` и `read`. Разбор встроенных DER через `openssl x509`
  нашёл subject `SecTools Test User` в цепочке с `WINGTECH Root CA 1`.
  По SHA-256 DER с `xbl.elf` из подписанного OTA совпали только два
  сертификата Qualcomm XBL Sec (корень и SubCA), с `abl.elf` совпадений нет.
  Поля subject/issuer и общие DER не проверяют подпись ELF, происхождение
  из пакета ONYX или доверие PBL. NO-GO для отправки кандидата сохраняется.
- **VERIFIED_SOURCE:** в [дереве до реорганизации Loaders](https://github.com/bkerler/Loaders/tree/4fdea5fbd3073e639b8dc1b1e8a8292042db0abf)
  тот же Git blob `6461308…` одновременно назван `bqx2_peek` (SDM636),
  `asus_peek` (SDM630) и хранится в `Loaders/asus_wingtech/`. Все три
  пути отслеживаются до одного коммита
  [`First release` (`69c7ddf`)](https://github.com/bkerler/Loaders/commit/69c7ddfb8af182d6fe618342c8958fc1d219bd01)
  от 2021-01-15. Те же три алиаса сохраняются в деревьях `d204545…`,
  [gitlink `Loaders`](https://github.com/bkerler/Loaders/tree/b39741a9b96160755b963819d52dfe589f7a3a62)
  из [`edl` за октябрь 2022](https://github.com/bkerler/edl/tree/f6b94da5faa003b48d24a5f4a8f0b8495626fd5b)
  и [снимке за декабрь 2022](https://github.com/bkerler/Loaders/tree/06b48dbc3b3aea2f33f09aeb54953fd2113e6939).
  Проверка recursive trees по `sdm636|000cc0e1|bqx2|qc_sdm636` и по Git blob
  не выявила `QC_SDM636.bin` в этих снимках; три алиаса — один бинарник.
  В снимках [Firehose-Finder за 2021](https://github.com/hoplik/Firehose-Finder/tree/8bc2346ed39e4d714ceca6119c1faa46f4d82111)
  и [2022](https://github.com/hoplik/Firehose-Finder/tree/1fc2b6beb7befbbf814dfbdcbe1b618c82667d26)
  тот же фильтр по деревьям не дал совпадений. Вложенные архивы и другие
  коллекции не перебирались; первичный пакет и файл автора не найдены.
- **VERIFIED_SOURCE:** локальные `edl_1.txt`, `edl_2.txt`, `rawprogram0.xml`
  побайтно совпали с членами [публичного ZIP](https://github.com/bkerler/edl/files/6978698/edl_log_xml.zip),
  SHA-256 архива `962117f44d1e0292e28ed9f5b8d795a2f032ae9f755c1d7e44d75145fdcd85dc`.
  **COMMUNITY_REPORTED:** `edl_1.txt:16–24` сообщает о Sahara upload
  и Firehose `NOP`; `edl_2.txt:156–229,374–412` показывает `configure`,
  чтения области GPT и начало readback `boot` до 256 из 131 072 секторов
  (0,2%). В логе нет завершения или проверки файла; имя programmer во
  втором логе не указано. Последующий комментарий автора о работе команд
  после исправления `progress` не сопровождается журналом завершения.
- **VERIFIED_SOURCE / COMMUNITY_REPORTED:** при офлайн-сравнении XML по
  `(label, start_sector, num_partition_sectors)` все 48 именованных разделов
  совпали по порядку и геометрии с [картой M0 из sysfs](partition-layout.md).
  Во всех строках XML — 512 B/сектор и physical partition 0; отдельно две
  служебные строки GPT. `userdata`: LBA 10 682 368, 50 388 959 секторов
  (25 799 147 008 B), до LBA 61 071 326 включительно. С записью fastboot
  в [M1](../milestones/M1-report.md#журнал-устройства-utc) совпали размеры
  `boot`, `recovery`, `system`, `vbmeta`. В этой записи нет `userdata`, а
  [M0](../milestones/M0-report.md) не использовал fastboot. В закреплённом
  [коде хоста](https://github.com/bkerler/edl/blob/01f84bf99a21ba4d378e17444a1dba7f7edb0c49/edl/Library/firehose_client.py#L285-L310)
  XML формируется до фильтра пропуска разделов. Это перечисление диапазонов,
  не доказательство чтения `userdata`, валидности GPT или идентичности
  экземпляра, его прошивки или programmer. XML не исполнялся.
- **VERIFIED_SOURCE:** в обоих исторических логах список из 18 `Supported
  functions` совпадает по порядку со [стандартным списком хоста](https://github.com/bkerler/edl/blob/01f84bf99a21ba4d378e17444a1dba7f7edb0c49/edl/Library/firehose.py#L928-L973).
  Список нельзя использовать как отпечаток бинарника: например,
  `getcrc16digest` отсутствует в ASCII кандидата. Наличие строк команд
  не доказывает их реализацию, а `TargetName=MSM8996` в логе и строка
  `MSM8996` в кандидате не идентифицируют бинарник, SoC или доверенный ключ.
- 2026-12-11 18:32 UTC: по согласию владельца оставлен [комментарий в #125](https://github.com/bkerler/edl/issues/125#issuecomment-7630731398)
  с просьбой указать исходный путь/коммит или SHA-256 файла, сборку и источник.
  Дампы, серийники и другие идентификаторы не запрашивались.
- **VERIFIED_SOURCE:** отдельного `vbmeta` или programmer не найдено ни в
  списке файлов проверенного OTA, ни по ссылкам на [странице ONYX](https://onyx-boox.ru/support/boox_kontiki2).
  В `updater-script` нет прямых ссылок на `vbmeta`, `firehose` или `rawprogram`;
  `compatibility.zip` содержит только manifest/matrix XML. В реконструированных
  `system`/`vendor` нет магии `AVBf` за 64 B до границы live-разделов
  (3 GiB / 800 MiB); реконструкция не показывает содержимое live `vbmeta`.
  **VERIFIED_DEVICE:** `adb shell` UID 2000 не имеет чтения `boot`, `recovery`, `vbmeta`.
- **VERIFIED_SOURCE:** полное руководство ONYX по ссылке на той же странице,
  стр. 13, документирует выход из зависания: держать Power около 20 секунд,
  отпустить, подождать несколько секунд и удержать около 3 секунд для
  включения. E-Ink может сохранить прежнее изображение. **UNKNOWN:** действует
  ли этот сброс на других экземплярах или после загрузки programmer.

В отдельной согласованной пробе **VERIFIED_DEVICE**: штатный Android
3.3.2-mc перешёл в `05c6:9008`, без загрузки programmer и доступа к разделам.
Владелец вернул Android кнопкой Power, ADB подтвердил штатную загрузку и
исчезновение EDL с USB; см. [журнал M1](../milestones/M1-report.md#контроль-входа-и-выхода-из-edl-без-programmer-согласован-отдельно).
Успешный возврат не доказывает восстановление при повреждённом ABL и не
разрешает запуск кандидата. Для малого бэкапа всё ещё нужен проверенный
programmer или другой штатный путь чтения.
