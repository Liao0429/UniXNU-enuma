# enuma SLPI / SSC Sensors Bring-Up Progress (2026-12-24)

## Status: Partial Stop-Loss (3 Rounds) — Moving to Goal 2

### Completed & Verified on `<enuma-serial>` (`v137`–`v139`, `CRASH total=2`, Zero Regressions)
- **Zero-write `persist` ext4 reader**: Ported `J716fExt4Ro.{h,c}` (`Denis0x00-UniXNU-j716f @ bb3e147`) into `package/sensors/` and layered `kOpenExt4` in `EnumaSlpiProbe.cpp` (`RAM overlay 12×12 KiB` -> `tombstone` -> `RO ext4 persist` -> `82 KiB sensors.pack` -> `/sys/devices/soc0/*`). Zero physical writes to `persist` / `modem` / `modemst1` / `modemst2`.
- **Zero-bloat LUN 4 `modem` SLPI loader**: Added `loadSlpiMbnFromModemLun4()` reading `/image/slpi.mdt` + `/image/slpi.b%02u` via `j716f_fat16_mount()`. `repack_slpi_addon.py --pack-only` packs ONLY 82 KiB `sensors.pack` into `gpuaddon-nativemetal.bin` (`payload.img = 172 MiB`, `boot.img = 175 MiB`).
- **HID & `COM4` wiring**: Wired `binding_board.py`, `binding_hid.py` (using `j716f` `NativeHidInput.cpp` with `enuma` strings, `1600×2560` edge constants, `0xFF15/2` orientation ts child), `EnumaHidStandin.cpp`, `EnumaUsbCdc.cpp` (`COM4 sensor`), and `profile.json` (+33 lines).
- **Host test**: `test_sensors.c` passes 100% under `-fsanitize=undefined` (`49 entries, 82446 bytes`, `EnumaSensorsTest: PASS`).

### Live Telemetry Progression
- `v137`: `SENSOR st=10 err=-102 rdy=1 frpc=1(0) qrtr=1(14)` (`CRASH total=2`) — SLPI booted cleanly; stopped at fail-closed SMMU check (`-102`).
- `v138`: `SENSOR st=10 err=-2 rdy=1 frpc=1(0) qrtr=1(38)` (`CRASH total=2`) — EL1 SMMU bypass (`smmuWriteArg=1`) cleared `-102`; SLPI hit `crash reason (424): err_qdi.c:1038:EF:sensor_process:0x1:TMR_CLNT_1:0x86:dog_virtual_user.c:240:USE` (SLPI `sensor_process` watchdog timeout because `frpc=1(0)` served 0 reverse RPCs).
- `v139`: `SENSOR st=10 err=-2 rdy=1 frpc=1(0) qrtr=1(41)` (`CRASH total=2`) — `klog` ring cap (`32768 B`) rolled past the early `INIT_ATTACH` failure message before capture.

### Exact Next Step When Resuming Goal 1
1. Add `frpc_last_err`, `smmu_gfsr`, and `persist_mounted` fields directly into `struct enuma_sensor_telemetry` / `COM4 sensor` output (immune to `klog` ring rollover).
2. Capture `INIT_ATTACH(PD=2)` `rc`/`dspRet` and `GFSR`/`GFSYNR0`/`GFSYNR1` on live hardware (check `sid_pos`/CB9 SMMU bypass in `uefi-enuma/Silicon/Qualcomm/QcomPkg/Library/ArmSmmuDetachLib/ArmSmmuDetachLib.c` if HYP rejects EL1 writes).
3. Add `sensorMode=4` ALS (`0x20/0x41` lux) + verify Control Center Rotation Lock / Settings Auto-Brightness MobileGestalt/ADT flags once streaming is live.

## UI / Gestalt / Control Center Requirement (2026-12-24)
When resuming SLPI FastRPC to bring accel/gyro/ALS online, ALSO wire end-to-end iPadOS UI exposure:
- ADT / MobileGestalt capabilities: `accelerometer`, `gyroscope`, `ambient-light-sensor`
- Control Center rotation-lock toggle UI
- Settings -> Display & Brightness -> Auto-Brightness switch & live ALS response
- `CoreMotion` / `backboardd` live sensor consumption verification (not only `COM4` telemetry)

## `v146`–`v148` EL1 SMMU Stop-Loss Evidence (2026-12-24)
- **`v146`**: `SENSOR st=10 err=-102 rdy=1 frpc=1(0) qrtr=1(14) frpc_err=-102 att=0/0 smmu=0x0/0x0/0x0 persist=1` — read-only ext4 `persist` mount succeeded; failure pinned to `setupSlpiSmmuAndDma()`.
- **`v147`**: `smmu=0xe0000049/0x2a61650c/0x0` — hardcoded `lastBank=73 (0x49)` had `sctlr=0x2a61650c, cbar=0x0`.
- **`v148`**: scanned ALL banks `9..73` -> `smmu=0xe000004a/0x2a61650c/0x0` (`banks=74`, none ready/free for EL1).
- **Root cause & exact resume step**: SM8250 `apps_smmu@15000000` banks are HYP-locked / pre-configured by UEFI/ABL. Next step: configure CB9 bypass for SLPI SIDs `0x541..0x543` inside `uefi-enuma` `ArmSmmuDetachLib` (pre-HLOS), NOT from EL1 XNU.

## Update `v153`–`v155` (SMMU Blocker SOLVED via Shared CB8 Bypass)
- **UEFI Fix (`uefi-enuma@4665585`)**: New bank `CB9` (`v151`/`v152`) fell back to fastboot; **reusing the proven `AudioCb` (CB8, `SCTLR=0xE0` 1:1 bypass)** for `{0x1801, 0x541, 0x542, 0x543}` booted cleanly (`COM4_OPEN=32.1s FLIPS>=4=65.4s`, `CRASH=2`, `AUDIO st=5 amps=8/8`, `AUDIO_MIC rc=0 dmic=2 peak=1 nz=474`, zero regression).
- **`v153` / `v154` / `v155` Live Telemetry**:
  ```
  SENSOR st=10 err=0 rdy=1 frpc=1(4) qrtr=1(17) accel=0,0,0 gyro=0,0,0 als_mlux=0 orient=0 hid=0/0/0 frpc_err=0 att=0/0 smmu=0x0/0x0/0x0 persist=1
  FRPC_TRACE:
  [0] h=0 m=0 rc=0 'apps_std'
  R0 h=0 m=0 rc=0 in=41 out=279
  [1] h=1 m=19 rc=0 '/sys/devices/soc0/hw_platform'
  R1 h=1 m=19 rc=0 in=110 out=12
  R2 h=1 m=4 rc=0 in=24 out=536
  R3 h=1 m=4 rc=0 in=24 out=536
  ```
- **Current exact stop point**: `INIT_ATTACH(PD=2)` succeeds (`0/0`), `adsp_listener_init2` succeeds, `apps_std` open & `fopen_with_env('/sys/devices/soc0/hw_platform')` & 2× `fread(512)` all return `rc=0` (wire format verified byte-for-byte against `Denis0x00-UniXNU-j716f`), after which SLPI stops issuing `apps_std` reverse RPCs and `SUID 'accel'/'gyro'/'ambient_light'/'device_orient'` return `count=0`. Resume by checking SLPI's `hw_platform` / `sns_registry` / `TFTP_RFS` / `Servreg` expectations on `enuma`.
