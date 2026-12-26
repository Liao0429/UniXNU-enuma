# enuma NativeMetal (Adreno 650)

The former 26-patch queue (`0001`–`0026`), `patch_pm4_a650.py`, `a650_reg_guard.hpp`,
`pm4_a650_test.cpp`, and `ios165_metal_compat.h` have been refactored into a clean
upstream-tracked fork:

- Upstream base: `https://github.com/UniXNU/NativeMetal.git` (`main` @ `13fdbea`)
- Fork branch: `https://github.com/wh1stl3/NativeMetal.git` (`feat/enuma-a650`)

## Commit & Hook Structure (`feat/enuma-a650`)
1. `pm4-a650`: standalone Adreno 650 PM4 backend (`cpp/pm4-a650/`) and unit tests (`cpp/pm4-a650/tests/pm4_a650_test.cpp`). `cpp/pm4-a740/` is untouched.
2. `adreno`: minimal `NM_ADRENO650_CHIP_ID` (`0x06050002`) dispatch hooks across `schema/`, `cpp/air-to-nir/`, `rust/backend-xnu-adreno/`, and `rust/native-metal-v2-ffi/`.
3. `ios17/enuma`: minimal A650 UBWC `0xFF` flag fill and iOS 17 / `iPhoneOS16.5.sdk` compatibility shims (`ios165_metal_compat.h`, `dpu-ubwc` bootargs fallback, UBWC snap linear mirror, RenderBox/WidgetKit withhold, `AegirPoster` XR10 policy, `Adreno650` `familyName`, file-URL normalization).

## Build & Repack
On macOS VM:
```bash
bash build_nativemetal_ios_a650.sh
```
On host (declaring all subsystem entries via manifest, assembling `gpuaddon-nativemetal.bin` + `owner-trust-nativemetal.bundle` from scratch, and verifying 100% Mach-O trustcache coverage):
```bash
python3 -B scripts/assemble_rootfs_overlay.py --stage-nm-bundle out/nm-a650-staging/NativeAdrenoMetal.bundle
```
