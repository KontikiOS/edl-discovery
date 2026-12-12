# Hardware & Software EDL Entry (`05c6:9008`) — Reference Pointer

For the full English guide covering all verified entry/exit methods (`adb -d reboot edl`, `<power value="reset"/>`, forced Power-button reset), `xbl.elf` / `abl.elf` disassembly findings (`BootIntoDload` `0x1bf8`, `fedl` `0x140324e4`, `DloadCookieAddr=0x01FD3000`), diagnostic `05c6:900e`, and owner-only Nova3 PCB test-point notes (`BOOX_M2_NOVA3_V10`, MobileRead `t=344195`), see:

- **[Hardware & Software EDL Entry](../edl-recovery/hardware-edl-entry.md)**

> [!IMPORTANT]
> **Independent Hardware EDL Entry remains `UNVERIFIED` on this Kon-Tiki 2 unit.** While `adb -d reboot edl` and clean Firehose exit work reliably, PCB test points (`FORCE_USB_BOOT`) have not been opened or shorted on Kon-Tiki 2.
