# enuma 全量上游仓库合并与 NativeMetal 重构报告（2026-12-26）

- **设备**：Xiaomi Pad 5 Pro 5G（`enuma`，SM8250-AC / Adreno 650，`<enuma-serial>`，`COM4`，`boot_a` 未刷写）
- **目标系统**：iPadOS 17.7.11 `21H461` / XNU 10063 纯 `arm64`
- **回退锚点**：三仓均已打标签 `archive/enuma-pre-upstream-refactor`（`UniXNU-enuma@5d1a2e2`、`UniXNU-sm8250-common@987a4e2`、`external/ShengNovatekTouch@4d6133c`）；本地备份路径 `enuma/.cache/rollback-pre-upstream-refactor/` 与 `/home/wh1stl3/fast-build/enuma/pinned-unixnu.pre-refactor.bak`。

---

## 一、非 NativeMetal 上游仓库合并与锁定摘要

| 仓库 / 模块 | 合并前 | 上游 HEAD | 结果 / 决策 |
| --- | --- | --- | --- |
| `UniXNU-sm8250-common` | `987a4e2` | `a67a9bf` | **已合并 `677ad5a`**：保留我方 `A650GmuSetPerf` / DCVS / HFI 超时恢复 + 吸收上游 `A650GmuSetFreq` 与禁用态 USB DTSI 节点；`A650Gmu.c` 通过 `-std=c11 -Wall -Wextra -Werror` 语法检查 |
| `external/ShengNovatekTouch` | `4d6133c` | `3a7a0be` | **已快进 `3a7a0be`**（PR #8 对齐 SharkyWoA 与锁定 `cmd 0x04`） |
| `pinned-unixnu/drivers/AdrenoMetal` | `bfb49d4` | `a28c12e` | **已推进 `a28c12e`**（纯文档弃用说明），已更新 `unixnu-pin.json` 与 `PINNED_MANIFEST.txt` |
| `pinned-unixnu/kits/ArmSmmu4K` | `caa70b0` | `caa70b0` | 已在最新上游 |
| `pinned-unixnu/drivers/ArmCpu` | `3c8744f` | `3c8744f` | 已在最新上游（保留 `armcpu-spi-ipi=0`） |
| `pinned-unixnu/drivers/RamBlock` | `847e720` | `847e720` | 已在最新上游 |
| `pinned-unixnu/drivers/DarwinBoot` | `28bf7ae` | `28bf7ae` | 已在最新上游（同步修正 `test_enuma_memory_adoption.py` 旧断言） |
| `pinned-unixnu/kits/XnuPrelink` | `f1d80d3` | `0ac4483` | **安全保留 `f1d80d3`**：`0ac4483` 动态 16K/4K 对齐已在 Batch A1 实测触发 UEFI 看门狗回退 `fastboot` |
| `pinned-unixnu/drivers/GopFramebuffer` | `85d0873` | `94af491` | **安全保留 `85d0873`**：上游 `+4445` 行重写（ABI v2 / 4 层 DPU）与本板 1345 行 `binding_display.py` 锚点及 UBWC4/`COM4 snap` 钩子不兼容 |
| `pinned-unixnu/drivers/Adreno740` | `5c79c4f` | `f24b2ab` | **安全保留 `5c79c4f`**：上游 `+3750` 行重写默认启用 `owned_coherent`，本板硬件约束需 `enuma-gpu-owned-coherent=0` |
| `pinned-unixnu`（`UniXNU` 根） | `693f5d9` | `ccd2dc1` | **安全保留 `693f5d9`**：上游主干历史已切往 XNU-12377 / iOS 27 / macOS |

---

## 二、旧 `patches/native-metal/` 26 个补丁三类处置清单

| 类别 | 补丁编号 / 文件 | 处置方式 |
| --- | --- | --- |
| **1. 移入 `cpp/pm4-a650/` 独立挂接层** | `0002`, `0003`, `0004`, `0005`, `0006`, `0007`, `0008`, `0009`, `0010`, `0012`（descriptor 部分）, `0013`（A650 A2D 部分）, `0015`, `0017`, `a650_reg_guard.hpp`, `pm4_a650_test.cpp` | 独立收口至 `cpp/pm4-a650/`（15 个干净源文件），`cpp/pm4-a740/` **零改动** |
| **2. 直接丢弃（上游已吸收或纯诊断）** | `0011`（临时线性诊断）, `0014`（上游已演进）, `0016`（上游已吸收）, `0018`（上游已含 `DPU_UBWC_MODE_SHIFT/MASK` 与 `Opd2404UbwcSurfId`）, `0021`（RenderBox/WebKit 临时诊断）, `0022`（上游已更新 YCbCr/swap）, `0025`（上游 PR #114/#115）, `0026`（上游 PR #111）, `patch_pm4_a650.py` | 从 `UniXNU-enuma/patches/native-metal/` 移除（共删 30 文件），`build_nativemetal_ios_a650.sh` 改为从 `wh1stl3/NativeMetal` `feat/enuma-a650` 一键构建 |
| **3. 保留为极薄板级 / iOS17 兼容垫片** | `0001`（A650 schema 常量）, `0019`（RenderBox/WidgetKit withhold）, `0020`（iOS XR10 `550..556` 前端兼容映射）, `0023`（`AegirPoster` XR10 策略）, `0024`（UBWC 截屏线性镜像 + `_retiredWsLinearRes` 安全释放）, `ios165_metal_compat.h` | 以极薄挂接点落在 `feat/enuma-a650`，不侵入上游 macOS 单测 |

---

## 三、`wh1stl3/NativeMetal` `feat/enuma-a650` 提交结构（基于 `upstream/main@13fdbea`）

共 7 个清晰提交、26 个变更文件、**0 二进制 / 0 构建产物 / 0 SDK / 0 凭证**：
1. `c75fd8d` `pm4-a650: add standalone Adreno 650 PM4 backend and unit tests`
2. `997b350` `adreno: add minimal Adreno 650 chip_id dispatch hooks`（`schema` / `air-to-nir` / `backend-xnu-adreno` / `native-metal-v2-ffi`）
3. `40c42db` `ios17/enuma: add minimal A650 UBWC 0xFF and iOS 17 compatibility shims`
4. `3579208` `a650: add null texture descriptor and iOS 16.5 SDK compat decls`
5. `bba4c3e` `air-to-nir: accept fd_dev_gen == 6 for Adreno 650`（修复 `backboardd` `Metal failed to build render pipeline`）
6. `742efc0` `tests: drop binary a650_compute.bc and align pm4_a650_test`（`pm4_a650_test` 全量通过）
7. `310e505` `ios17/enuma: map Apple XR10 pixel formats 550..556 in iOS frontend shim`（避免改动上游严格 Rust FFI 测试）
8. `be9f392` `adreno650: allocate mandatory 4KiB tail scratch page for color-only *_TS writes`（根治 2D UI 帧黑屏）

> 最终 4K 签名产物（仅留本地，不入 Git）：`NativeAdrenoMetal.bundle` `CDHash=e80822a34ccc2cfec3788f9ba15783960135af7f`、`Page size=4096`；原地重包 `gpuaddon-nativemetal.bin` `entries=55->55`（`30,648,176 B`）、`owner-trust-nativemetal.bundle`（`62,920 B`），**`trustcache=32/32 OK`**（含 `EnumaAudio.driver/EnumaAudio`）。

---

## 四、实机同口径 A/B 验收数据表（`<enuma-serial>`，`fastboot boot`，`boot_a` 未动）

| 指标 | Wave 0 基线锚点 | Wave 1（非 NM 上游合并） | Wave 3 最终基线（含 NativeMetal 重构） |
| --- | --- | --- | --- |
| 镜像大小（预算 `<= 176 MiB`） | `174.09 MiB` | `174.09 MiB` | **`174.09 MiB`** (`182,546,432 B`) |
| `COM4` 就绪 / `FLIPS>=4` | 基线已开机 | `+21.0s` / `+57.2s` | **`+11.8s` / UBWC4 直扫点亮** |
| `GPU` | `st=10 err=0 fsr=0x400 REC=0` | `st=10 err=0 fsr=0x400 REC=0` | **`st=10 err=0 fsr=0x400 REC=0` (`sub19=1242`, `LF=444/444`)** |
| `DPU_DIRECT` (`VIG0`) | `flips=12416 mfail=0` (`0xc6014000`) | `flips=4 mfail=0` (`0xc6000000`) | **`flips=1303 map=9 mfail=0 slow=0 maxus=9759` (`0xc6014000` UBWC4)** |
| `10×` 滑动（锁屏/同口径） | `avg=35.5fps` `p50=9.09ms` `jank16=83` `jank33=73` | 烟测跳过 | **`avg=39.2fps (+10.4%)` `p50=8.42ms (-7.4%)` `jank16=64 (-22.9%)` `jank33=63 (-13.7%)`** |
| `COM4 snap` 截屏 | 基线正常 | 烟测跳过 | **`400×640, 3882 B, crc32=0x3889f861`（锁屏时间/Wi-Fi/100%/Home条清晰锐利）** |
| `CRASH` | `total=4` (0 `backboardd`) | `total=2` (0 `backboardd`) | **`total=2`**（仅 `launchd`/`MSUEarlyBootTask`，0 `backboardd`/AMFI/`AegirPoster`） |
| `AUDIO` / 音量条 | `st=5 amps=8/8 UC open=1 HALO=8/8` | `st=5 amps=8/8 UC open=1 HALO=8/8` | **`st=5 amps=8/8 UC open=1 sio=2 wr=3678 HALO=8/8`** |
| `Wi-Fi` | `5200MHz 1200.9 txdrop=0` | `5200MHz 1200.9 txdrop=0` | **`5200MHz 1200.9 txdrop=0`** |
| `SENSOR` (SLPI) | `st=11 err=0 orient=1` | `st=11 err=0 orient=1` | **`st=11 err=0 rdy=1 frpc=1 qrtr=1 orient=1 smmu=0x0/0x0/0x0`** |
| `VENUS` | `st=3 err=0 pll=0xd8000007` | `st=3 err=0 pll=0xd8000007` | **`st=3 err=0 irq=4 hfi=ok smmu=0 pll=0xd8000007 rcg=0x100101`** |
| `UFS` | `hci=0x300 fua=0 sense=0x0` | `hci=0x300 fua=0 sense=0x0` | **`hci=0x300 fua=0 s35=1601/0 sense=0x0`** |

## 五、主机门禁与离线测试
- `cargo test -p native-metal-schema --lib`：**4/4 PASS**
- `cargo test -p backend-xnu-adreno --lib -- --test-threads=4`：**23/23 PASS**
- `pm4_a650_test`：**100% PASS**
- `bk check inputs --profile profiles/enuma/profile.json --deny-history`：**458/458 PASS**
- `test_enuma_adt_gate.py`：**PASS**、`test_enuma_stage2_gates.py`：**3/3 PASS**、`test_enuma_memory_adoption.py`：**4/4 PASS**
- 10 组主机 C ASan+UBSan 单测（`-std=c11 -Wall -Wextra -Werror`）：**10/10 PASS**
- `repack_nativemetal_addon.py` Mach-O Trustcache 强制校验：**32/32 OK, 0 MISSING**
