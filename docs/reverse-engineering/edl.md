# Восстановление и Qualcomm EDL — только исследование

**VERIFIED_SOURCE**: [bkerler/edl](https://github.com/bkerler/edl) реализует
Sahara/Firehose, чтение partition table, разделов, диапазонов и eMMC user area.
EDL обычно `05c6:9008`; `900e` — не то же самое (см. [Note Air 1](../research/external-projects.md)).
PBL/ROM принимает programmer по собственной политике; совпадение SDM636 и
eMMC не доказывает совместимость. Нужны происхождение, хэш, идентификация
chip/OEM key из протокола, профиль eMMC/DDR и pass короткого повторяемого чтения.
M0 не подключался к EDL и не отправлял loader.

| Конкретный результат | Статус |
|---|---|
| [Issue bkerler #125](https://github.com/bkerler/edl/issues/125#issue-969625510), [успех после исправления progress](https://github.com/bkerler/edl/issues/125#issuecomment-898057184), август 2021 | **COMMUNITY_REPORTED**: на Kon‑Tiki 2 SDM636/eMMC смогли читать разделы. Ветка также описывает проблему USB-драйвера Windows и исключение прогресса; нет верификации loader-хэша и полного flash/restore для этой платы. |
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
