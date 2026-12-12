# Hardware & Software EDL Entry (`05c6:9008`)

> [!IMPORTANT]
> Independent hardware EDL entry (PCB test points) on this specific Kon-Tiki 2 unit is **UNVERIFIED**. Do **not** open the enclosure or short unknown pads while software entry (`adb reboot edl`) works.

## 1. Methods Matrix

| Method | Works Without `XBL`/`ABL`? | Status | Details |
|---|---|---|---|
| `adb -d reboot edl` | No (requires booted Android) | `VERIFIED_DEVICE` | Sets `DloadCookieAddr=0x01FD3000` (`0x10`) and resets into Sahara `05c6:9008`. |
| Qualcomm PBL ROM fallback | **Yes (Mask ROM)** | `INFERRED` | Standard Qualcomm PBL enters Sahara `05c6:9008` automatically if `xbl` and `xblbak` fail to load or authenticate (untested on this unit). |
| PCB test points (`FORCE_USB_BOOT`) | **Yes (Mask ROM)** | `COMMUNITY_REPORTED` (Nova3) / `UNKNOWN` (Kon-Tiki 2) | Reported working on `BOOX_M2_NOVA3_V10` (`t=344195`) by shorting two gold pads near a corner screw at power-on/USB connect. Exact Kon-Tiki 2 pad layout unconfirmed. |
| ABL button sequence (`BootIntoDload`) | No (requires intact `XBL` & `ABL`) | `VERIFIED_SOURCE` (`abl.elf`) / `COMMUNITY_REPORTED` (Nova3) | `LinuxLoader.efi` `0x1bf8` checks `ScanCode` `0x02`/`0x08` + `PON Reason` bit 4 over `50..99` ticks. Reported flaky on Nova3 (`t=344195`). |
| Deep-flash cable (USB D+ to GND) | No on SDM636 Type-C | `VERIFIED_SOURCE` (`xbl.elf`) / `COMMUNITY_REPORTED` | Failed on Nova3 (`t=344195`, post #4187133). XBL `fedl` (`0x140324e4`) skips EDL when charger type != `SDP_CHARGER`. |

## 2. Findings from Stock `xbl.elf` & `abl.elf` (`13752` OTA)

- **`abl.elf` → `LinuxLoader.efi` (`VERIFIED_SOURCE`):**
  - `0x1bf8` (`GetBootIntoMode`): polls key `0x02`/`0x08` (Home/Back on this board). With `PON Reason` bit 4 set: holding `50..99` ticks sets `BootIntoDload` (`0x3538f`); holding `100` ticks triggers recovery; without bit 4, `100` ticks triggers `BootIntoFastboot` (`0x353b0`).
  - `0x1de8` (`GetBootIntoModeRecovery`): hold Power (`>= 30` ticks), release, then press Power 5 times (`seg[0..4]`) → `BootIntoRecovery` (`0x354e7`).
  - No `reboot-edl` or `oem edl` fastboot commands appear in `LinuxLoader.efi` strings.
- **`xbl.elf` (`VERIFIED_SOURCE`):**
  - `uefiplat.cfg`: `DloadCookieAddr = 0x01FD3000`, `DloadCookieValue = 0x10`, `SharedIMEMBaseAddr = 0x146BF000`.
  - `fedl` (`0x140324e4`, flag `0x1407bb78 = 1`): polls PMIC VBUS and charger type (`SDP=0`, `DCP=3`, `INVALID=8`). Non-SDP types branch away (`fedl, chgr_det_timeout`), explaining why D+/D- shorting deep-flash cables fail.
  - `KPDPWR_N` / `RESIN_N` strings belong to power-on hold validation, not an XBL button-only EDL trigger.

## 3. Owner-Only Test-Point Guide (Hard-Brick Last Resort)

> [!CAUTION]
> The E-Ink ED078KC2 glass substrate cracks easily under flex or torsion. Never use bare tweezers on unverified pads.

1. **Verified Nova3 PCB reference photos (`t=344195`, `LinuxReaderer`):**
   - Full PCB overview: [imgur.com/LrkZWeP](https://imgur.com/LrkZWeP), [imgur.com/N2wU1N0](https://imgur.com/N2wU1N0)
   - Corner screw test pads (`BOOX_M2_NOVA3_V10`): [imgur.com/AV2ucJk](https://imgur.com/AV2ucJk) (shows 3 square-framed pads along top edge and 2 square-framed + 2 circular gold pads along left edge)
   - Battery connector & soldered leads: [imgur.com/gNFO4gj](https://imgur.com/gNFO4gj)
2. **Safe procedure (only if `adb`/`fastboot`/PBL fallback fail):**
   - Pry the rear cover gently without twisting the display panel.
   - Disconnect battery if socketed (note `gNFO4gj` also shows soldered leads — exercise extreme caution).
   - Compare board silkscreen against `BOOX_M2_NOVA3_V10` and photograph the corner pad cluster.
   - Use a **100 Ω – 1 kΩ current-limiting resistor** (per Renate, post #4187158) rather than a bare wire; check `GND` vs `~1.8 V` pull-up with a multimeter first if available.
   - Hold the resistor across the candidate pad pair while plugging in USB to the host PC (and press Power 1–2 s if required); release immediately once `05c6:9008` enumerates.
