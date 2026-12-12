# Аппаратный и программный вход в Qualcomm EDL (`05c6:9008`) на Kon-Tiki 2

Краткий справочник способов входа в Emergency Download Mode (Qualcomm Sahara `05c6:9008`) и их применимости при разных уровнях повреждения загрузочной цепочки.

## 1. Сводка способов и их статус

| Способ | Работает без `XBL`/`ABL`? | Статус | Примечание |
|---|---|---|---|
| `adb reboot edl` (из Android) | Нет (нужен рабочий Android) | `VERIFIED_DEVICE` | Перезагружает с cookie `DloadCookieAddr=0x01FD3000` (`0x10`); возврат без прошивки подтверждён через Power и `<power value="reset"/>`. |
| Автоматический fallback PBL при битом/пустом XBL | **Да (уровень Mask ROM)** | `INFERRED` | Стандартное поведение Qualcomm PBL ROM при отсутствии валидного `xbl`/`xblbak` (на данном экземпляре не проверялось). |
| Аппаратные test points (`FORCE_USB_BOOT`) на PCB | **Да (уровень Mask ROM)** | `COMMUNITY_REPORTED` (Nova3) / `UNKNOWN` (данный Kon-Tiki 2) | На плате `BOOX_M2_NOVA3_V10` (MobileRead `t=344195`) замыкание пары контактов у углового винта вводило в `05c6:9008` при нерабочем boot/recovery. Точная пара пятаков именно на плате Kon-Tiki 2 не проверялась. |
| Кнопочные комбинации (`BootIntoDload` в ABL) | Нет (нужны целые `XBL` и `ABL`) | `VERIFIED_SOURCE` (`abl.elf`) / `COMMUNITY_REPORTED` (Nova3) | В `abl.elf` (`LinuxLoader.efi`, `0x1bf8`) код `BootIntoDload` зависит от клавиш `0x02`/`0x08` (Home/Back), бита `PON Reason` и окна удержания `50..99` тиков. На Nova3 (`t=344195`) воспроизводилось нестабильно. |
| EDL deep-flash cable (замыкание D+ на GND) | Нет на данной платформе | `VERIFIED_SOURCE` (`xbl.elf`) / `COMMUNITY_REPORTED` | В `xbl.elf` (`fedl`, `0x140324e4`) переход пропускается при не-SDP типе зарядки (`DCP_CHARGER`/`INVALID`); на Nova3 (`t=344195`) кабель не сработал. |
| Режим `05c6:900e` (Diagnostic / Memory Dump) | Нет (не EDL) | `VERIFIED_DEVICE` (наблюдалось при M2-зависании) | `900e` — это режим ramdump/диагностики, **не** Sahara `9008`; Firehose туда не загружается. Выход: длительное удержание Power. |

## 2. Подтверждённые факты из анализа XBL и ABL (`OTA 3.3.2-mc`, build `13752`)

- **`abl.elf` (`LinuxLoader.efi`, `VERIFIED_SOURCE`):**
  - `0x1bf8` (`GetBootIntoMode`): при `ScanCode` `0x02` или `0x08` и установленном бите 4 `PON Reason` (`BootIntoMode detect begin`) удержание кнопки `50..99` циклов включает `BootIntoDload` (`0x3538f`), удержание все 100 циклов — recovery-ветку; без бита 4 — `BootIntoFastboot` (`0x353b0`).
  - `0x1de8` (`GetBootIntoModeRecovery`): удержание Power (`>= 30` тиков), отпускание и 5 нажатий Power (`seg[0..4]`) включает `BootIntoRecovery` (`0x354e7`).
  - Команд `reboot-edl` и `oem edl` в строках `LinuxLoader.efi` не обнаружено.
- **`xbl.elf` (`VERIFIED_SOURCE`):**
  - `uefiplat.cfg` задаёт `DloadCookieAddr = 0x01FD3000`, `DloadCookieValue = 0x10`, `SharedIMEMBaseAddr = 0x146BF000`.
  - В функции `fedl` (`0x140324e4`, `[0x1407bb78]=1`) опрашиваются VBUS и тип зарядного устройства PM660 (`SDP=0`, `DCP=3`, `INVALID=8`). При типе, отличном от `SDP_CHARGER` (`0`), ветка пропускается (`fedl, chgr_det_timeout`), что исключает работу классических D+/GND кабелей.
  - Проверки `KPDPWR_N` / `RESIN_N` относятся к удержанию питания; отдельной кнопочной комбинации EDL на уровне XBL не выявлено.

## 3. Проверенные способы выхода без модификации flash

- **Из живого Firehose (`VERIFIED_DEVICE`):** отправка `<?xml version="1.0" ?><data><power value="reset"/></data>` возвращает `ACK` и перезагружает устройство в штатный Android (~26 с до `18d1:4ee2` / ADB).
- **Из зависшего EDL / `900e` (`VERIFIED_DEVICE` по M1/M2 и руководству ONYX, стр. 13):** удерживать Power около 20 с до полного отключения, подождать несколько секунд, затем удерживать Power ~3 с для обычного включения (экран E-Ink может сохранять старую картинку до инициализации).

## 4. Гипотеза: аппаратный вход через test points (только для владельца при hard-brick)

> [!CAUTION]
> **Не вскрывать устройство при рабочем Android, fastboot или `adb reboot edl`.** Подложка E-Ink ED078KC2 очень хрупка на излом. Расположение контактов на Kon-Tiki 2 (емкостной тач, без Wacom) **не подтверждено** на данной плате и приведено по снимкам родственной платы Nova3 (`BOOX_M2_NOVA3_V10`, MobileRead [t=344195](https://www.mobileread.com/forums/showthread.php?t=344195)).

- **Подтверждённые фото родственной платы Nova3 (`COMMUNITY_REPORTED`):**
  - Общий вид платы: [imgur.com/LrkZWeP](https://imgur.com/LrkZWeP), [imgur.com/N2wU1N0](https://imgur.com/N2wU1N0).
  - Угол платы с маркировкой `BOOX_M2_NOVA3_V10` и группой золочёных контактов у винта (3 квадратных и 2 квадратных + 2 круглых пятака у левого края): [imgur.com/AV2ucJk](https://imgur.com/AV2ucJk).
  - Батарея и разъём/пайка питания: [imgur.com/gNFO4gj](https://imgur.com/gNFO4gj).
- **Порядок безопасной проверки владельцем:**
  1. Аккуратно снять заднюю крышку без скручивания дисплея; по возможности отключить питание/АКБ (на фото `gNFO4gj` провода питания подпаяны, соблюдать осторожность).
  2. Сравнить маркировку PCB с `BOOX_M2_NOVA3_V10` и сфотографировать тестовые площадки у угла платы.
  3. Не использовать голую металлическую перемычку на неизвестных контактах: использовать резистор **100 Ω – 1 kΩ** (и при наличии мультиметра предварительно найти контакт `GND` и подтянутый контакт `~1.8 V`).
  4. Кратковременно соединить предполагаемую пару `FORCE_USB_BOOT` ↔ `GND` через резистор в момент подключения USB к ПК (или подачи питания/Power 1–2 с); при появлении `05c6:9008` на хосте разомкнуть контакты.
