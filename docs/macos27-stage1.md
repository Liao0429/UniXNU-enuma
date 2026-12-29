# enuma macOS 27.3 stage1 work copy (2026-12-29, NAS, not boot-tested)

Work copy: `~/unixnu-enuma-macos/work-enuma/` (copy of wh1stl3/UniXNU-enuma
@ 62fd2a6652eda42ac10b6b94d1cf05dcadecb417, .git kept, uncommitted changes).
Reference: 7HE-W0R1D/UniXNU-pipa-macos27 @ de805df2780dd0924fc9b055582ff31e22623b6a,
UniXNU main @ 45d3308. No fetch, no kernel build, no device operation.

## Verified (nice -n 10, python3.12 — NAS default python3.10 lacks tomllib)
```
cd ~/unixnu-enuma-macos/repos/UniXNU
nice -n 10 ~/.local/bin/python3.12 ./unixnu defconfig enuma_macos_defconfig -D ../../work-enuma --os macos-27 --out ../../out-stage1   # rc=0
nice -n 10 ~/.local/bin/python3.12 ./unixnu status -D ../../work-enuma --os macos-27 --out ../../out-stage1                        # rc=0, 200 patches
nice -n 10 ~/.local/bin/python3.12 ./unixnu defconfig enuma_defconfig -D ../../work-enuma --out ../../out-stage1-ipados             # rc=0 (iPadOS base unbroken)
```
Logs: `~/unixnu-enuma-macos/logs/stage1-work-{defconfig,status}.log`;
.config 113 lines (SW_PAC/LEGACY_DISPLAY/ADRENO=y, CAMERA/DP=n).
Status tail: `soc sm8250 local (feeds) (dirty)` +
`not reproducible: 1 local source(s) are not pinned by unixnu.lock` (expected).

## Changes
1. **Soc feed**: `socs/sm8250/` copied from pipa (60K, xnu + xnu-12377 series);
   `feeds.toml` git FFT pin 166235e -> `local = "socs/sm8250"` (least-change,
   reproducible from repo, no fetch). Provenance + enuma dtsi deltas
   (ufs label alias, inert gpu/gmu/gpu_smmu nodes) in
   `socs/sm8250/PROVENANCE-enuma.md`. Side effect: iPadOS17 soc dtsi/patch
   order changes vs FFT — re-check before relying on it there.
2. **patches/xnu-12377/**: 21 pipa patches copied verbatim + series with
   per-patch direct/port/skip notes. Direct: 01-06,08-12,16,17,21,23.
   Keep-verbatim-port-later: 13,14,15,18,19,22 (hooks inert / default no-op).
   Skipped: 07 diagnostic trace (565L). pipa_* symbols kept until the
   PipaSwPac Tier2/3 package is ported with them.
3. **board.toml macOS os_overrides** (~240 lines): components (pipa mac list),
   kernel defconfig/fragments (arch+soc+macos.config; base keeps ipados.config)
   /patch_series (device xnu series omitted — enuma's is xnu-10063 board
   patches; pipa's is comment-only)/archives whole-table replace,
   embedded_components, payload size_mib=189 (boot slot 192MiB math in
   board comments; pipa 224 impossible), tools=false, kernel_args 56 args /
   963 bytes (enuma-* board args, vsync=60 bring-up on 120Hz 2560x1600 panel),
   install seed entry, adt defaults/product (no notch), payload.adt
   chip_id=6050 / owned_memory 0x170000000 (5.75GiB of 8GiB, TODO re-derive
   from UEFI memmap) / root_match = profile OS UUID / macos_identity,
   runtime (data_gib=180, seed tool, arm64e-macos27 audio/wifi/bt targets),
   bootimg template=false. `[package.defconfig]` macos mapping added.
   Base + configs/*.toml author-local `/mnt/d/...` archive paths replaced
   with `device:scripts/...` (scripts exist in repo).
4. **configs/enuma_macos_defconfig**: stage1b 90-line draft merged, header
   updated. PIPA_* symbols + pipa-ufs/ath11k archive paths + Data UUID are
   placeholders for stage2 driver port / seed generation.

## Remaining blockers (next stage, in order)
- **8 missing archive builders** (kernel preflight will list them):
  build-pipa-armcpu, build-pipa-ufs, build-link-stubs, build-platform-power,
  build-verified-root-key, build-adreno650, build-pipa-ath11k,
  build-gop-legacy-display. Enuma iPadOS17 counterparts exist but are
  arm64-ios17 ABI — retarget/port, do not substitute. Largest:
  build-gop-legacy-display (display NT36523/KTZ8866, touch, HID, AKS,
  PipaSwPac Tier2/3, 8xCS35L41+Halo audio vs pipa AW88261).
- **Data seed UUID**: defconfig still pipa placeholder E730F698...;
  regenerate with scripts/make-macos-data-seed.py against macOS OS image
  (external: IPSW members already on NAS, seed tooling/hdiutil-class step).
- **userdata LBA**: no [userdata] geometry until enuma GPT measured on
  device; data_gib=180 assumes ~225.8GiB userdata.
- **owned_memory / dtsi GPU nodes / vsync 120**: verify vs UEFI memmap,
  dtbo, display driver.
- **Toolchain/Xcode**: kernel build needs Linux toolchain setup or Xcode;
  not attempted in stage1. Patch *application* (git apply vs xnu-12377
  source) also untested — status only checks series existence/order.
