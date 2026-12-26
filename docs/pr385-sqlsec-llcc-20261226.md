# UniXNU PR #385 + sqlsec + SM8250-AC LLCC 专项验收报告（2026-12-26）

设备：Xiaomi Pad 5 Pro 5G（`enuma`，SM8250-AC / Adreno 650，`<enuma-serial>`，`boot_a` 未触碰，`COM4`，iPadOS 17.7.11 `21H461` / XNU 10063 纯 `arm64`）。

## 1. 交付项与提交

| 项 | 仓库 / 分支 / 提交 | 核心内容 |
| --- | --- | --- |
| Item 1（XNU 10063 PR #385 + 120Hz 优化） | `UniXNU-enuma` `main @ a490158` | 移植 `arm64-user-ssbs-default.patch`（`user-ssbs=1`）与 `arm64-commpage-crypto-from-isar0.patch`；确认 `sched_preemption_disable_debug_mode=0` / `interrupt-masked-debug-mode=0`；配合 `binding_display.py` / `EnumaDpuSmmu.cpp` / `EnumaCpuFreq.cpp` / `EnumaGpuStage1.cpp`（含 DCVS 死区修复 `downCount`/`low_ns`） |
| Item 2（Mesa `ir3` 3 补丁 + `sqlsec` 2 修法） | `wh1stl3/NativeMetal` `feat/enuma-a650 @ 18f1362`（**已推送 GitHub**） | Mesa `ir3` 合入 PR #385 三补丁（`ir3-fuse-subgroup-reduce-clusters`、`ir3-opt-hoist-simplify-imul`、`ir3-dedup-preamble-slots`，位于 `macos-vm:~/unixnu/.cache/mesa-work`）并重编 `libfreedreno_ir3.a`；`NativeAdrenoMetalV2.mm` 实现 `ca-free-wakeup` 动态读 `CAWindowServerDisplay.minimumFrameTime` 及 CoreGraphics `IOSurface` 映射前 GPU `waitUntilCompleted` 同步；4K 签名 `CDHash=267b5c809983c8383bcf39f5d276e08257407da4`；通过 `scripts/assemble_rootfs_overlay.py --stage-nm-bundle` 确定性重包 `gpuaddon-nativemetal.bin`（`30,657,368 B`, 55 entries）与 `owner-trust-nativemetal.bundle`（`62,584 B`, 32/32 Mach-O OK） |
| Item 3（SM8250-AC 高通 LLCC） | `UniXNU-enuma` `main @ be3ddd9` | 新增 `enuma-llcc=0\|1\|2`（默认 `2`，支持 `enuma-llcc=0` 零 MMIO 回退）：`EnumaGpuStage1.cpp` 映射 `0x09200000`/`0x09600000`（`0x50000`，不触碰 EDAC/DRP）激活 `LLCC_CPUSS(SCID=1)`、`LLCC_GPUHTW(SCID=11)`、`LLCC_GPU(SCID=12, WRSC_EN)`；`EnumaA650HwInit.{h,c}` 仅 RMW `GBIF_SCACHE_CNTL1(0x3c02)[24:0]=0x00c6318c`（不触碰 `[29:25]` 或 `CNTL0`）；`EnumaUsbCdc.cpp` 输出 `GPU_LLCC` 遥测；同步修正 `patches/native-metal/README.md` 引用 |
| 收尾清理（`EnumaBootSplash.h`） | `UniXNU-enuma` `main @ 5c45074` | 核实 XNU `v_baseaddr`（`VM_WIMG_WCOMB`/`VM_WIMG_IO`）与 `bootMapping`（`kIOMapInhibitCache`）非 Write-Back，保留 `dsb st` 并补齐注释与 `ENUMA_SPLASH_NO_WEAK_FRAME_NS` 开关说明（当前独立未接入） |

## 2. 7 场景 A/B 量化对比（`<enuma-serial>`，`fastboot boot`）

| 场景 | 基线 (avg / p99 / low1 / j33) | Item 1 (`a490158`) | Item 2 (`18f1362`) | Item 3 (LLCC `mode=2`) | Item 3 vs 基线 |
| --- | --- | --- | --- | --- | --- |
| `2_lockscreen_swipe` | `82.9 / 62.41ms / 10.3 / 11` | — | `91.6 / 25.71ms / 20.1 / 2` | **`96.7 / 19.35ms / 39.3 / 0`** | avg `+16.6%`, p99 `-69%`, low1 **`3.82×`**, j33 `11→0` |
| `3_unlock_x` | `51.5 / 95.93ms / 10.0 / 10` | `92.9 / 32.56ms / 23.4 / 1` | `76.3 / 33.47ms / 24.4 / 2` | **`120.0 / 12.44ms / 76.6 / 0`** | avg **`+133%`**, p99 **`-87%`**, low1 **`7.66×`**, j16/j33 **`0/0`** |
| `1_transition_3x` | — | `105.3 / — / 20.1 / —` | `81.5 / 49.21ms / 20.1 / 7` | **`111.5 / 20.51ms / 27.4 / 1`** | vs Item 2: avg **`+36.8%`**, p99 **`-58%`**, j33 `7→1` |
| `4_app_cold_launch` | `76.0 / 76.00ms / 12.6 / —` | — | **`104.8 / 26.82ms / 30.3 / 0`** | `df=20`（冷启动帧数少） | Item 2 实测 avg `+37.9%`, p99 `-65%`, low1 `2.40×` |
| `6_control_center` | `102.2 / — / 25.1 / —` | `87.6 / — / 28.0 / —` | `86.5 / 28.84ms / 20.2 / 1` | `86.6 / 34.70ms / 24.0 / 3` | low1 `+18.8%` vs Item 2 |
| `5_app_switcher` | `96.2 / — / 17.1 / —` | `76.0 / — / 21.5 / —` | `64.4 / 46.59ms / 21.0 / 9` | `59.2 / 48.35ms / 20.4 / 10` | low1 `+19.3%` vs 基线 |
| `7a_10x_swipe_y` | `66.9 / — / 14.2 / —` | **`107.4 / — / 25.0 / —`** | `95.0 / 30.97ms / 29.3 / 1` | `95.1 / 41.50ms / 20.5 / 4` | avg `+42.2%`, low1 `+44.4%` vs 基线 |
| `7b_10x_swipe_x` | `81.3 / — / 17.7 / 5` | `94.7 / — / 24.3 / 2` | **`110.3 / 32.06ms / 24.5 / 3`** | `90.6 / 34.23ms / 26.0 / 4` | low1 `+46.9%` vs 基线 |

## 3. LLCC 实机遥测与子系统回归检查

- 镜像：`out/current/bootimg-0.bin`（`182,546,432 B` / **`174.09 MiB <= 176 MiB`**）
- 开机时间：`COM4_OPEN_S=24.27s`，`t=69.25s flips=3`，`t=131.83s flips=4`（Item 1 双启为 `24.25/70.67s`、`24.14/65.55s`；Item 2 为 `24.24s / flips=3 @ 66.14s`）
- LLCC 遥测：`GPU_LLCC mode=2 hw=0x2000000 st0=0x404004c1 cpuss=0x1 gpu=0x1 htw=0x1 gbif=0xc6318c wrsc=0x1800`
- GPU / 显示：`GPU st=10 pub=1 err=0 rc=0 fsr=0x400 GPU_REC n=0 (sub19=1785, wait6=1785, LF=271/271)`，`DPU_DIRECT mfail=0`
- 外设：`AUDIO st=5 amps=8/8 HALO=8/8`、`Wi-Fi 5200MHz en0=1 txdrop=0`、`SENSOR st=11 err=0 smmu=0x0/0x0/0x0`、`VENUS st=3 err=0 hfi=ok smmu=0 pll=0xd8000007 rcg=0x100101`、`UFS sense=0x0`
- 稳定性：`CRASH total=2`（仅 `launchd`/`MSUEarlyBootTask`，0 `backboardd`/AMFI）
- 保电收尾：跑分后 `BATT_FG m_ma=-347 mA, m_soc=98%`，已立即经 `COM4 fastboot` 安全重启回 `fastboot`（`<enuma-serial>`）。

## 4. 门禁结果

- `bk check inputs --profile profiles/enuma/profile.json --deny-history`：**PASS**（460/460，0 历史依赖）
- Python 门禁：`test_enuma_adt_gate.py` **10/10**、`test_enuma_stage2_gates.py` **3/3**、`test_enuma_icloud_stage1.py` **2/2**
- 主机 C ASan+UBSan（`-Wall -Wextra -Werror`）：`test_a650_hw_init`（含 `test_llcc_scid`）、`test_buttons`（7/7）、`test_fastchg`（28/28）、`test_venus`、`test_audio`（16/16）、`test_sensors`、`test_nvt36523`（3/3）、`test_rtc`（6/6）、`test_wifi_tlv`（5/5）全部 **PASS**。
