# enuma P0 渲染/几何/网络/横屏/无缝启动实机验收报告（2026-12-27）

设备：Xiaomi Pad 5 Pro 5G（SM8250-AC / `enuma` / iPadOS 17.7.11 `21H461`），全程仅 `fastboot boot`（严禁刷写 `boot_a` 或 UFS 敏感分区）。

## 1. 核心闭环与量化结果

### 1.1 Issue #2 — 抖音（Aweme）视频纯色界面（**已闭环验收**）
- **根因**：
  1. `cpp/air-to-nir/src/air_to_nir.cpp` 与 `bitcode_reader.cpp` 已移植legacy `inttoptr` inline sampler 解码与 `FN_INST_STORE_OLD`，但 `air_to_nir_cabi.cpp:717-718` 会用 `base.find("-a750r3")` 截断 `kRevision*` 前缀，导致抖音在持久化的 `NSCachesDirectory/air-v3` 中持续命中旧坏缓存；
  2. `objc/NativeAdrenoMetalV2/NativeAdrenoMetalV2.mm:42289-42296` 先将 `fmt` 改为 `NM_FMT_BGRA8_UNORM` 再计算 `p0Bpp`，导致 `420v`/`420f` 校验失败。
- **修复**：
  - `air_to_nir_cabi.cpp`：还原 `kRevision*` 的 `-enuma-smp1-` 前缀，改为递增第 639 行实际生效的 `tag`：`air-to-nir-v121-enuma-smp2-tpcap`；
  - `NativeAdrenoMetalV2.mm`：`convertYcbcrFmt != 0u` 时按 Y 平面 `1`/`2` 计算 `p0Bpp`，并排除 `convertYcbcrFmt != 0u` 进入 `p0RotMode`；
  - 重生 `air-cache.nmpack`（`462` 条目、`899,788 B`、`fmt_ver=12 cabi_ver=6 chip_id=0x6050002`、`sha256=fc104f90c85ac0d5c1d5279ab74b724d2310843088b21cdfe0424c39abedb791`），离线 `strings` 确认 `NativeAdrenoMetal`（`1` 命中）与 `air-cache.nmpack`（`462/462` 命中）均含新 `tag`。
- **实机验收（Wave B3 `boot2`，`CDHash=5cc3c0e9c0cfd3eea712953ee81aa28b1f7a8db2`）**：
  - 抖音视频流平板 ROI 量化（`218×323`）：
    - `pad_01.png`: `roi_std=40.76 grad=(4.13,2.83) uniq_q=156`
    - `pad_03.png`: `roi_std=42.42 grad=(4.50,3.25) uniq_q=165 diff_prev=31.44`
    - `pad_05.png`: `roi_std=36.07 grad=(4.85,3.03) uniq_q=187 diff_prev=27.34`
    - `pad_06.png`: `roi_std=36.90 grad=(3.03,2.95) uniq_q=118 diff_prev=29.88`
  - 画面呈现清晰锐利的多纹理动态视频（人物、幕布、舞台光柱、文字弹幕、右侧互动栏、底部导航栏），100% 铺满 `1600×2560`。
  - B 站启动页及横屏界面色彩正常（无偏粉红回归）。
  - 稳定性：`GPU_REC n=0`、`GPU_LF calls=2279 hits=2279 ep_retry=0`、`GPU_METH sub19=2421 wait6=2430`、`fsr=0x400`，0 个抖音/`backboardd`/`SpringBoard` 崩溃。

### 1.2 Issue #1 — 新装 App 竖屏铺满 `1600×2560`（**已闭环验收**）
- **修复**：`profiles/enuma/package.py` 新增 `SB_BYPASS_CLASSIC_MODE_TEXT_FIXUP`，绕过 `SBApplication::_bypassesClassicMode` 硬编码尺寸表缺失 `800×1280` 的限制。
- **实机验收**：QuarkHD（`fill_w=1.000 fill_h=1.000`）、抖音、B 站、App Store、地图、天气均完整铺满 `1600×2560`，无异常黑边裁剪，触摸坐标精准，零崩溃。

### 1.3 Issue #13 — `EnumaBootSplash.h` 接入启动链（**视觉闭环**）
- **修复**：`profiles/enuma/arkv-objects.py` 在 `diag_level == 0` 下启用 `#define ENUMA_SPLASH_NO_WEAK_FRAME_NS 1` + `#include "EnumaBootSplash.h"`；`package/EnumaBootSplash.h` 首次绘制清除顶部 UEFI 残留文本（`top_rows = 720u`）与底部绿点（`height - 96u`），展示 `320×6` 圆角细进度条。
- **实机验收**：冷启黑底细进度条 → 居中白 Apple logo → 锁屏无缝交接，零闪烁/零残字/零花屏。热缓存 `FLIPS4_S=70.67s`（Wave B3 `boot2`，vs 基线 `69.53s` 约 `+1.1s`）。

### 1.4 Issue #3 — 系统自带联网 App（**部分闭环，留待续跟**）
- **修复**：
  - `patches/xnu/enuma-amfi-dyld-inject.patch` 补全 `AppStore`；
  - 新增 `patches/xnu/enuma-appleid-compat-inject.patch`（移植自 `Kerfand-UniXNU-fuxi`），在 `bsd/kern/kern_exec.c` 中为 `Weather`、`Music`、`Stocks`、`Maps`、`AppStore` 注入 `DYLD_INSERT_LIBRARIES=/usr/lib/libredwood_store.dylib`（匹配 XNU 10063 `bsd/sys/imgact.h` `ip_simulator_binary` 上下文）。
- **实机验收（Wave B4/B5/B6）**：
  - **App Store**：完全在线，推荐图、排行榜、应用图标秒开；
  - **地图**：完全在线，高清矢量地图切片与精准蓝色定位圈秒开；
  - **Wave B5/B6 深化修复**（经 2 轮 `Gemini Neon (High)` 反汇编核查定位）：`enuma-appleid-compat-inject.patch` 改为后缀匹配（覆盖 `/private/var/staged_system_apps/`、`WeatherWidget`、`StocksWidget`、`com.apple.weatherkit.authservice`）；`rw_sapd_sign()` 改走 raw POSIX TCP socket（`127.0.0.1:6969`）；移除 `hook_mescal_sigFromDataErr` 与 `hook_mescal_session_signErr` 两处假 1 字节 `"\0"` 签名；移除 `itunescloudd` 早退并将 `Music`/`itunescloudd` 纳入 `g_is_store_proc`/`g_needs_kc_compat` 及 `hook_fetch_media_token`；
  - **暂停状态（按 3+2 止损规则记入 `ISSUES.md` #3）**：**天气** 仍显示 `鄞州区 --`（需补 `connect()` `errno` 与 `redwood_anisetted.log` 尾部取证）；**Apple Music** 仍显示 `你已离线`（非 `/sign` 的 `/`、`/store`、`/md`、`/kbsync` loopback 调用仍走 `NSURLSession`，被沙盒 ATS `-1022` 拦截）。

### 1.5 Issue #5 — 横屏 3 处视觉遗留（**① 边界同步已合入，待物理横屏核验**）
- **修复**：在 `wh1stl3/NativeMetal` `NativeAdrenoMetalV2.mm` 新增 `_pendingGpuRotDirtyTextures` 与 `_flushPendingGpuRotWrites`，将旋转 IOSurface 的 A2D blit 同步前移至每个 render-pass 结束边界（`endEncoding`）。
- **产物**：`CDHash=1e83c1e6bd786fc6ad7ed5d0499cb7fbb5d4285b`，`gpuaddon-nativemetal.bin`（`32,253,280 B`, 56 entries），`owner-trust-nativemetal.bundle`（`62,608 B`, 3 modules, `macho=33/33 sig=1/1 extra=17/17 OK`）。
- **竖屏零回归**：Wave B4 实机 Spotlight 与控制中心清晰锐利，`GPU_REC n=0`、`GPU_LF calls=7011 hits=7011 ep_retry=0`、`GPU_METH sub19=8538 wait6=8545`、`fsr=0x400`。
- **遗留说明**：因平板竖立于支架且 `COM4` 无 `orient` 命令，横屏 6 场景视觉核验留待 `ISSUES.md` #5。

## 2. 产物哈希与门禁
- **Wave B3 `bootimg-0.bin`**：`182,546,432 B` (`174.09 MiB <= 176 MiB`)，`sha256=A14C4885F63B08ACAD6FCB5EDF0D11989DF21C060E2857D266E4704C58F18823`
- **Wave B4 `bootimg-0.bin`**：`182,546,432 B` (`174.09 MiB <= 176 MiB`)，`sha256=E8823B68D1A5D9055B6CC671772121E6424C4E8461DDBE41649AB464AE0EE693`
- **Wave B5 `bootimg-0.bin`**：`182,546,432 B` (`174.09 MiB <= 176 MiB`)，`sha256=64624A843B4E36CEEAABC5891C229E52D43E32CCF9D34D353CFA0279309040D6`
- **Wave B6 `bootimg-0.bin`**：`182,546,432 B` (`174.09 MiB <= 176 MiB`)，`sha256=B1E74717D03C142DF8FA844EC31C42A69D93D5CE630A220FD4AE2AB15C3817D9`
- **门禁**：
  - `bk check inputs --deny-history`：`465 unique files, 0 failures, 0 historical dependencies`
  - `scripts/test_enuma_adt_gate.py`：`10/10 OK`
  - `test_enuma_stage2_gates.py`：`3/3 PASS`
  - 零新增 `-Wno-*`，零闭源二进制/截图入库。
