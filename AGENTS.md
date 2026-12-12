# KontikiOS — Repository & Safety Rules (`edl-discovery`)

*(Translated from the project's original `KonOS` safety policy; `kon-*` and `ram-probe` internal identifiers remain unchanged where compatibility requires.)*

- Keep raw dumps, device-specific partitions, decompilation outputs, and logs in gitignored `artifacts/`. Commit only documentation, scripts, tests, and sanitized derivatives.
- Never commit serial numbers, interface MAC addresses, `/data` user contents, books, user packages, calibrations, credentials, or proprietary vendor binaries (`LICENSE_RESTRICTED`). File readability on a live device is not permission to copy or publish it.
- Always distinguish evidence levels: `VERIFIED_DEVICE`, `VERIFIED_SOURCE`, `COMMUNITY_REPORTED`, `INFERRED`, and `UNKNOWN`. Always record the exact device build, data source, and limits of inference.
- Architectural safety invariant: preserve stock PBL, XBL, XBLBAK, ABL, stock recovery, both GPTs, RPMB, eFuse, `modem*`, and calibration partitions. Any persistent write or bootloader modification requires explicit owner consent and a verified backup.
- Keep read-only backup tooling (`tools/recovery/firehose_ro.py`, `tools/recovery/edl_backup.py`) strictly free of write commands. Keep bounded write-validation code isolated (`tools/recovery/firehose_wr_test.py`) with hard-coded LBA/LUN guards.
- Enforce USB permissions without world-writable nodes (`GROUP="adbusers", MODE="0660"`), use explicit command timeouts, verify normal Android return after EDL sessions, and never blindly retry stalled flash operations.
- Licensing: original host tools/tests are MIT and original documentation is CC-BY-SA-4.0; see the repository license files. Vendor firmware remains `LICENSE_RESTRICTED` and is not covered by either license. Keep it out of Git; the owner's separate public Firehose mirror is not a project license grant.
