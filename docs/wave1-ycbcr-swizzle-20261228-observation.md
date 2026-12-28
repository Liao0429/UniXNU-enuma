# Wave 1 Observation — `#41` App Store 静态截图偏色修复（2026-12-28）

## 根因
- `wh1stl3/NativeMetal` (`feat/enuma-a650`) 提交 `dc12752` 对 `MTLPixelFormat 540/543` (`420v`/`420f`) 启用了零拷贝 A650 TPL1 双平面硬件采样（`bindBiPlanarYCbCr = YES`），但 `cpp/pm4-a650/src/descriptors_a740.cpp::format_default_swizzle()` 漏掉了 `NM_FMT_YCBCR_420V / NM_FMT_YCBCR_420F / NM_FMT_YCBCR_P010`，导致落入默认 `{X, Y, Z, W}`。
- Adreno TPL1 `FMT6_R8_G8B8_2PLANE_420_UNORM`（`SWAP=WZYX`）返回 `(X=Y, Y=Cb, Z=Cr)`，Apple shader 按 `(Cr, Y, Cb, 1.0)` 解析，导致白底亮洋红、黑底荧光绿。

## 修复与离线单测
- `mac-mini:~/nm-enuma-build` (`feat/enuma-a650` commit `6fef6f2`)：
  - `cpp/pm4-a650/src/descriptors_a740.cpp`：`format_default_swizzle()` 补齐 `NM_FMT_YCBCR_420V/420F/P010 -> {A6XX_TEX_Z, A6XX_TEX_X, A6XX_TEX_Y, A6XX_TEX_ONE}`。
  - `cpp/pm4-a650/tests/pm4_a650_test.cpp`：新增测试用例 14 校验 `420v`/`420f`/`P010` 全部四通道 swizzle、`TEX_MEMOBJ_6_PLANE_PITCH` 及 `plane1_gpu_va` (`dwords[7..8]`)；主机 `pm4_a650_test` PASS。
- 重编 `NativeAdrenoMetal.bundle`（复用 7,645 条 `air-cache.nmpack`），4 KiB 页签名 `CDHash=ba0a9ee5364d38796e748c176b59d3ea44a33a09`，`assemble_rootfs_overlay.py --stage-nm-bundle` 重打包：`gpuaddon-nativemetal.bin` (`29,355,160 B`, 51 entries)、`owner-trust-nativemetal.bundle` (`62,560 B`, 3 modules, `macho=31/31 sig=1/1 extra=17/17 OK`)。
- `out/current/bootimg-0.bin`：`182,546,432 B` (`174.09 MiB <= 176 MiB`)，`xnu-objects` 全命中缓存；`payload-1.bin` 已校验内嵌最新 `gpuaddon` 与 `owner-trust` SHA-256。

## 实机验收
- `fastboot getvar product` 确认唯一 `enuma`，`fastboot boot` 启动成功（`COM4` 17.8s 枚举）：
  - `GPU st=10 pub=1 lvl=1 busy=0 ok=36 err=0 rc=0`
  - `UFS hci=0x300 hw=0x40020000 fua=0 sense=0x0 rv=1325/624 zc=1325/31 pk=8`
  - `FRAMETIME n=256 avg=115.3fps(8.66ms) low1=28.2fps(35.40ms) p50=8.29ms`
  - `CRASH total=2`（仅早启 `launchd` / `MSUEarlyBootTask`）
  - 电池 `m_soc=99% m_ma=+252mA`（净补电）
- 用户目视确认：**App Store 静态截图色彩完全正常（`#41` 闭环）**。
- 顺带修复 `scripts/enuma_autotest.py` `VALID_KEYS` 遗漏 `"home"`（内核 `ENUMA_KEY_HOME=4` 与 HID Consumer `0x0C/0x0040` 已就绪）。
