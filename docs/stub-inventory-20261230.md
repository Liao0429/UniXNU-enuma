# F-stub inventory (2026-12-30, after EnumaDpuSmmu+backlight, 87 F stubs)

Source: scripts/build-gop-legacy-display.py FirstPassWeakDefaults.c generation.
Active config: display/eth/kbd/hid/touch/keystore/mdss/dpu staged;
gpu held (NativeAdreno recovery API), ath11k archive is first-pass stub
(2,608 B < 65,536 B gate).

## Ranked by landability (existing pipa/enuma impl, low risk first)

| # | Group | F stubs | Provider | Blocker / risk |
|---|-------|---------|----------|----------------|
| 1 | Gestures | 1 native_gestures_probe | package/Gestures.c | none; pipa-gesture default off. Panel geometry 1800x2880 vs enuma 1600x2560, adapt before enabling |
| 2 | FlipProbe | 2 native_flip_probe, native_flip_frame_offered | package/FlipProbe.cpp | none; pipa-flip default off (P1c gate hung pipa once, opt-in only) |
| 3 | PenCharger | 2 pipa_pen_charger_probe, pipa_pen_handle_touch_frame | package/PipaPenCharger.cpp | IOService/IOHIDDevice subclass needs macOS IOHIDFamily ABI staging like PipaKeyboard/PipaMacHidInput; pipa pen-charger pins/i2c differ on enuma |
| 4 | Touch/SLPI notify | 2 enuma_touch_wake, enuma_slpi_standby_notify | package/touch/EnumaTouchDriver.cpp (592L), package/sensors/EnumaSlpiProbe.cpp (3750L) | big drivers, may duplicate staged TouchProbe; SLPI size |
| 5 | Sleep/LLCC/RPMH | 10 pipa_llcc_*, pipa_rpmh_dump, pipa_sleep_* | package/GpuProbe.cpp | same GpuProbe gate as GPU (NativeAdreno recovery API); PipaPlatformSleep/PipaSensorsSleep only consume these weak_imports |
| 6 | GPU probe/fences/hang | 1+3+4 native_gpu_probe, native_adreno_fences*, pipa_gpu_* | package/GpuProbe.cpp | NativeAdreno recovery API missing in staged Adreno650 fork; SQE v0x112 staged |
| 7 | ath11k WiFi | 17 nw_wifi_* + 9 nw_wifi_scan/connect/... + nw_board_mac | drivers/PipaAth11kWifi + Ath12kWifi upper stack | Ath12kWifi deps/linux ath11k sources not staged on NAS; firmware blobs outside git |
| 8 | UFS hooks | 5 native_ufs_* | PipaUfs submodule (not in tree drivers/) | archive-06 builds pipa-ufs but these symbols have no provider in tree |
| 9 | Surface plane/UBWC | 6 native_legacy_surface_plane_* + 5 native_dpu_*ubwc* + copy_value | none found | needs IOSurface plane provider / DPU UBWC companion design |
| 10 | Adreno watch/trace/vsync | 3+2+2 arm/disarm/register_wake, gpu_trace_*, vsync_kick/state | none found in package | vsync provider absent; EnumaDpuSmmu vblank is separate sheng_dpu_* path |
| 11 | ArmCpu sleep | 2 armcpu_psci_raw, armcpu_sleep_set_wake_after | ArmCpu driver (archive-04) | symbols not exported in mac config; investigate ArmCpu build flags |
| 12 | Standby MMIO | 3 sheng_display_standby_mmio_ready/wait_awake, sheng_gpu_note_display_wait | none (EnumaBacklight iPadOS-listed) | standby path design |
| 13 | pipa_dpu_enable | 1 | referenced by PipaProf.c only | no provider |

Audio: no F stub (pipa_audio_probe not referenced in mac path);
PipaAudio is AW88261/WCD9380, enuma is 8xCS35L41 - do not stage pipa audio.

## This batch
Gestures + FlipProbe staged in macOS list, 3 F stubs deleted (87 -> 84).
Both boot-arg default off; no MMIO touched unless explicitly enabled.
