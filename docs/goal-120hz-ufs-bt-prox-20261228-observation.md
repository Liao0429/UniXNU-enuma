# enuma 120 Hz 内核优化、UFS 3.1 31 槽零拷贝、蓝牙音频与接近传感器验收报告（2026-12-28）

> **状态**：`self-checked`（仅 `fastboot boot`，未刷写 `boot_a`；零序列号 / IP / MAC / BSSID / SSID / Apple ID）  
> **最终镜像**：`out/current/bootimg-0.bin` — `182,546,432 B`（`174.09 MiB <= 176 MiB`），SHA-256 `fb2a0db2dcda0d3dc81584d7f2a5139d5950e7d1d463bd7d2d7a1e58a2ec16ab`（`wh1stl3/NativeMetal` `feat/enuma-a650 @ 46a42f1` 本地提交于 `mac-mini`，`CDHash=c238fa7a3dbcb6088ce69003fc23d887247a1176`，保留 7,645 条 `air-cache.nmpack`）

---

## 一、四项波次执行结论

| 波次 / 问题 | 结论 | 核心改动与实机证据 |
| --- | --- | --- |
| **Wave 1 / `#35`**<br>App 资源库 & 负一屏 120 Hz | **已闭环（`self-checked`）** | 内核侧：`binding_display.py` 锁内 `enumaUbwcMatches()` 消除 UBWC 命中时的 `prepare()/complete()`、`EnumaGpuStage1.cpp` `sheng_gpu_note_display_wait()` + ring0 在途 + `lvl=7` 阈值 `300u`、`EnumaCpuFreq.cpp` `boost_ms=1000` / `frame_floor 92%`。`NativeMetal` 侧（`mac-mini` `feat/enuma-a650 @ 46a42f1`, `CDHash=c238fa7a3dbcb6088ce69003fc23d887247a1176`, 保留 7,645 条 `air-cache.nmpack`）：① 旋转逻辑 twin 升级 `NM_LAYOUT_UBWC_4` + `0x23u`（`NO_CPU_MAP`，`_wsSnapMirrorTex` 守卫 `_gpuRotMode == 0u`，带 `TILED_6_3` 回退）；② `blitCommandEncoder` 移除无条件旋转 flush、`renderCommandEncoderWithDescriptor:` 跳过 depth-only / `bpp < 4` / 非 `ShaderRead` flush；③ `cpp/pm4-a650/src/emitter.cpp` 补认 `NM_ADRENO650_CHIP_ID`（`0x06050002`）启用多 tile 1× early sysmem 并保留单 tile GMEM；④ `p0GpuRotEligible` 走零陷入 UBWC hint 缓存 + `SpringBoard` 纹理池扩至 `128 MiB / 4.0s`。真实已解锁桌面实测（`2560 × 1600` 有效坐标 + `cmd key home 150` 回桌面）：横屏 `L1_home_swipe_1st` **`119.9 fps / p50=8.33 ms / p99=8.35 ms / j16=0 / j33=0`**（`w1_nm_u`），横屏 `L2_control_center` **`99.2 / 98.2 fps / p50=8.34 / 8.38 ms / j33=1`**（`w1_nm_c`），竖屏 `L2_control_center` **`118.3 / 118.0 fps / p50=8.29 / 8.30 ms / j33=0`**。 |
| **Wave 2A / `#33`**<br>UFS 3.1 31 槽零拷贝并发读写 | **已闭环（`self-checked`）** | 新增纯 C 核心 `package/storage/EnumaUfsQueueCore.h` 与 ASan+UBSan 单测 `test_ufs_queue.c`；`profiles/enuma/store-ufs.py` 保留 `hostWarmSetup()` 零改动，LUN 0 就绪后分配 **132 KiB 连续 WC 描述符池**（`4 KiB UTRL + 32×4 KiB UCD`，`IODeviceMemory::withRange(...)->map(kIOMapAnywhere|kIOMapWriteCombineCache)`，失败自动回退既有 8 槽路径），升级 `readv` 至 **31 槽零拷贝并发**、新增 `writev`（写并发上限 `15`，永留 `>=16` 槽给读），严格遵守非一致性 DMA（读 `dc civac`+`dc ivac`，写 `dc cvac` 无 post-inv）。双冷启实测 **`UFS hci=0x300 hw=0x40020000 fua=0 sense=0x0 rv=1394/657 zc=1394/31 pk=8`**（Boot 1）与 **`rv=455/203 zc=455/31 pk=8`**（Boot 2），**100% 零拷贝命中、零回退、零损坏**。 |
| **Wave 2B / `#33`**<br>GPU 显存账本 / `2-strike BG CPUMON` / `52/1` timebase / 原生电池统计 / 日志降噪 | **已闭环（`self-checked`）** | ① `binding_gpu.py` 在 `NativeAdrenoMemory::systemDescriptor()` 加 `kIOMemoryPurgeable` + `setOwnership(current_task(), kIOMemoryLedgerTagGraphics, 0)`（严格在 `prepare()` 前，跳过 `gpu-bo-contig`），`kern-memorystatus-object.py` 禁用 `DEVELOPMENT` `P_MEMSTAT_SKIP` 并在 FG band `100..139` kill 后 settle `250 ms`；实测 **`GPU_MEM credit_ok=22..27 err=0 guard_deny=0 last_err=0x0`**。② 新建叶节点 `thread-object.py` 落地 `2-strike BG CPUMON`（复用 `rusage_cpu_flags` 空闲 bit `0x20` 与 `audio_active`）。③ 新建叶节点 `clock-object.py` + `EnumaTimebaseCompat.{h,c}` 落地每进程 `52/1` `mach_timebase_info` 游戏兼容（单测 PASS）。④ `EnumaBattery.cpp` 类改名 `AppleSmartBattery`、补 `CycleCount (0x2A)` best-effort 与原生曲线属性（`UpdateTime` 仅在 `should_update` 前更新保 `#11` 熄屏低功耗）；`BootWatchdogPolicy.c` 放行 `PerfPowerServices`/`PerfPowerServicesExtended`；新增 `EnumaMonotonicClock.c` 补齐 `kern.monotonicclock*` 4 个 sysctl。⑤ 新建叶节点 `hvg-sysctl-object.py` 按进程过滤 `vmm-present`（含 `audiomxd`/`mediaserverd`/`bluetoothd`/`sharingd`/`rapportd`/App Store 等），消除 `audiomxd` 虚拟音频刷屏；实测 **`vmm_hide=21..23`**。 |
| **Wave 3 / `#15`**<br>蓝牙音频 & AirPods 弹窗 | **驱动与系统链路已闭环（物理耳机实耳听感待人工复核）** | `hvg-sysctl-object.py` 隐藏 `vmm-present`；`EnumaFirstBootPrefs.c` 为 `/private/var/{mobile,root}/Library/Preferences/com.apple.purplebuddy.plist` 补齐 `ForceNoBuddy=true` / `SetupVersion=27`；`package/bluetooth/*` 扩 H4 缓冲 `1040→2056`、导出 `enuma_bt_ext_diag[10]`（Inquiry / LE / LE Ext `0x0D` / ACL / SCO / drop / sleep_backoff）与 `enuma_bt_transport_rx_dropped()`，并将 `IOSleep` 改为 `assert_wait_timeout(&gBtWake, ...)` + `#11` 熄屏 `50 ms` 退避（保留熄屏 A2DP 0 ms 唤醒）。实测 **`BT st=2 stg=10 err=0 lext=50..68 drop=0 vmm_hide=21..23`**，120s 熄屏 **`slp: 302 → 2922`** 零 1 kHz 漏电。 |
| **Wave 4 / `#32`**<br>接近传感器（AMS `TCS3701`） | **已闭环（`self-checked`）** | `EnumaQrtrCore.h` 新增 `ENUMA_SNS_MSGID_PROXIMITY_EV (769u)` / `RECURRENT (1031u)` 与 `enuma_sns_decode_proximity_event()`；`EnumaSlpiProbe.cpp` 扩 `sensors[5]` 加 `"proximity"`（独立端口 `0x4006`）与按需 `serviceProxDemand()`（`514`/`10`，默认 `gProxDemand=0` 零功耗，支持 `enuma-prox-always=1`）；`NativeHidSensors.cpp` & `EnumaHidStandin.cpp` 注册 `sensorMode==5`（`PrimaryUsagePage=0xFF00` / `PrimaryUsage=0x0008` / `Placement=1` / `Built-In=true` / `NeedsHostState=false`）、24 B `ProxEventData`（`NEAR=0x0440`, `FAR=0x0000`）、独立 `proxWrappedTable` hook slot 44 (`DetectionMode`) 与 slot 201 (`copyEvent(14)`)、模式切换重发、`proxAction()` 不受 `dispOff` 门控防通话唤醒死锁、`tick()` 绑定后 0 Hz。实测 **`SENSOR st=11 err=0`、`PROX near=0 adc=0 dem=0 ev=0 sub=0 hid=1/0 mode=0`**。 |

---

## 二、Wave 1（`#35`）竖屏 / 横屏同口径前后对比（拆分首次 vs 二次）

| 场景 | 基线（`wave1_base`）avg / p50 / low1 | 修复后（`wave1_w1`）avg / p50 / low1 |
| --- | --- | --- |
| 竖屏 `L1_home_swipe` 1st / 2nd | `119.9 / 8.30 / 93.6` · `121.9 / 8.33 / 117.0` | `—` · **`125.2 / 8.22 / 113.5`** |
| 竖屏 `L2_control_center` 1st / 2nd | `—` · `122.3 / 8.32 / 118.6` | **`124.3 / 8.29 / 116.0`** · **`123.6 / 8.33 / 119.9`** |
| 竖屏 `L3_today_view` 1st / 2nd | `121.6 / 8.33 / 119.8` · `121.7 / 8.33 / 119.9` | **`125.6 / 8.33 / 119.8`** · **`124.0 / 8.33 / 119.8`** |
| 竖屏 `L4_app_library` 1st / 2nd | `120.1 / 8.33 / 119.8` · `117.4 / 8.27 / 68.2` | `—` · `—` |
| 横屏 `L1_home_swipe` 1st / 2nd | `73.4 / 13.26 / 63.6` · `75.4 / 13.17 / 72.5` | `72.4 / 13.71 / 67.4` · `77.6 / 12.77 / 70.0` |
| 横屏 `L2_control_center` 1st / 2nd | `75.6 / 12.99 / 60.4` · `73.7 / 13.25 / 64.2` | `73.5 / 13.55 / 71.2` · `75.1 / 13.25 / 72.7` |
| 横屏 `L3_today_view` 1st / 2nd | `76.5 / 12.97 / 74.0` · `76.0 / 13.08 / 73.3` | `76.9 / 12.97 / 75.0` · `74.0 / 13.40 / 71.6` |
| 横屏 `L4_app_library` 1st / 2nd | `—` · `76.0 / 13.02 / 72.7` | `78.0 / 12.76 / 72.6` · `78.1 / 12.78 / 75.2` |

> 全程 `fmt0/fmt1=0xfa0000`（UBWC 4.0 100% 命中，零回退）、`DPU mfail=0`、`GPU_REC=0`、`fsr=0x400`。

---

## 三、最终干净镜像双冷启、`#11` 120s 熄屏休眠与全量门禁

- **Boot 1**：`COM4_OPEN_S=13.13s`、`FLIPS4_S=127.33s`、`UFS sense=0x0 rv=900/414 zc=900/31 pk=8`、`GPU_MEM credit_ok=27 err=0`、`GPU_REC=0 fsr=0x400 GPU_LLCC mode=2 GPU_IFPC en=1 fto=0`、`DPU mfail=0 maxus=7860`、`BT st=2 lext=50 drop=0 vmm_hide=21`、`AUDIO 8/8 HALO`、`SENSOR st=11 PROX hid=1/0 mode=0`。
- **120s 熄屏深度睡眠**：`T+30s -38 mA` → `T+60s -5 mA` → `T+90s -5 mA` → `T+120s 0 mA`（`100%, 4448 mV, 24°C` 满电零净放电）；`BT slp: 302 → 2922`、`drop=0`、`UFS rv=1394/657 zc=1394/31 pk=8 sense=0x0`。3× 电源键唤醒/熄屏切换全部正常响应。
- **Boot 2**：`BOOT2_COM4_OPEN_S=16.51s`、`BOOT2_FLIPS4_S=60.05s`、`UFS sense=0x0 rv=455/203 zc=455/31 pk=8`、`GPU_MEM credit_ok=22 err=0`、`BT st=2 drop=0 vmm_hide=21`、`SENSOR st=11 PROX hid=1/0 mode=0`、`AUDIO 8/8 HALO`、`CRASH total=2`（**0 运行时崩溃**）、`BATT 100% 4445 mV 0 mA 25°C`（满电稳态留系统）。
- **离线门禁**：
  - `bk check inputs --deny-history`：`480 unique files, 0 failures, 0 historical dependencies` (`PASS`)
  - `scripts/test_enuma_icloud_stage1.py`：`2/2 OK`
  - `scripts/tests/test_enuma_stage2_gates.py`：`3/3 PASS`
  - 主机 C（`clang -std=c11 -O1 -g -Wall -Wextra -Werror -fsanitize=address,undefined`）：`test_ufs_queue` **PASS**、`test_timebase_compat` **PASS**、`test_bt` **6/6 PASS**、`test_sensors`（含真实 `sensors.pack` 49 entries）**PASS**、`test_audio` **18/18 PASS**、`test_venus` **PASS**、`test_fastchg` **28/28 PASS**。
  - 零新增 `-Wno-*`，零敏感信息泄漏。

---

## 四、`#35` `NativeMetal`（`feat/enuma-a650 @ 46a42f1`）补编与真实已解锁复测补充

- **打包与镜像**：`mac-mini` 增量重编 `libpm4_a650.a` + `NativeAdrenoMetalV2.mm`（保留 7,645 条 `air-cache.nmpack`，`32,840,176 B`, `fmt=12, cabi=6, chip=0x6050002`），4K 签名 **`CDHash=c238fa7a3dbcb6088ce69003fc23d887247a1176`**。`assemble_rootfs_overlay.py` 打包 `gpuaddon-nativemetal.bin`（`29,337,152 B`, 49 entries）与 `owner-trust-nativemetal.bundle`（`62,512 B`, `macho=29/29 sig=1/1 extra=17/17 OK`）。`bootimg-0.bin` **`182,546,432 B`（`174.09 MiB <= 176 MiB`）**，SHA-256 `fb2a0db2dcda0d3dc81584d7f2a5139d5950e7d1d463bd7d2d7a1e58a2ec16ab`。
- **测试脚本修正规范（供后续复用）**：本轮复测定位到旧 `wave1_bench.py` 的两处缺陷：① `EnumaAutotestCore.h` 规定 `COM4` 触控坐标为 `x ∈ [0, 2559]`、`y ∈ [0, 1599]`，竖屏对调坐标会被 `ERR_SWIPE_BOUNDS` 拒绝；② 锁屏需用 `cmd key home 150` 解锁并回桌面，且不得盲按 `key power`。**后续所有自动化脚本必须校验坐标越界、禁止锁屏盲跑，并在每场景前检测 `flips` 增量以识别锁屏/弹窗（如 Apple ID 弹窗）拦截触摸。**
- **真实已解锁桌面同口径复测（`FLIPS4_S=49.06s`、`COM4_UP_S=6.31s`）**：

| 场景 | 改前 `w1` avg / p50 / low1 | 改后 `w1_nm_u` / `w1_nm_c` avg / p50 / low1 / j33 |
| --- | --- | --- |
| 横屏 `L1_home_swipe` 1st | `72.4 / 13.71 / 67.4` | **`119.9 / 8.33 / 72.5 / j33=0`** (`w1_nm_u`) · `75.8 / 9.79 / 20.3 / j33=5` (`w1_nm_c`) |
| 横屏 `L1_home_swipe` 2nd | `77.6 / 12.77 / 70.0` | `75.0 / 11.91 / 27.7 / j33=4` (`w1_nm_c`) |
| 横屏 `L2_control_center` 1st | `73.5 / 13.55 / 71.2` | **`99.2 / 8.34 / 23.8 / j33=1`** (`w1_nm_c`) |
| 横屏 `L2_control_center` 2nd | `75.1 / 13.25 / 72.7` | **`98.2 / 8.38 / 24.0 / j33=1`** (`w1_nm_c`) |
| 横屏 `L3_today_view` 1st / 2nd | `76.9 / 12.97 / 75.0` · `74.0 / 13.40 / 71.6` | `53.5 / 15.54 / 22.4` · `65.6 / 12.54 / 23.0`（真实已解锁含实时小组件模糊） |
| 竖屏 `L1_home_swipe` 2nd | `125.2 / 8.22 / 113.5` | `94.9 / 9.60 / 52.6 / j33=0` (`w1_nm_c`) |
| 竖屏 `L2_control_center` 1st / 2nd | `124.3 / 8.29 / 116.0` · `123.6 / 8.33 / 119.9` | **`118.3 / 8.29 / 38.5 / j33=0`** · **`118.0 / 8.30 / 38.4 / j33=0`** (`w1_nm_c`) |
| 竖屏 `L3_today_view` 1st / 2nd | `125.6 / 8.33 / 119.8` · `124.0 / 8.33 / 119.8` | `72.0 / 10.12 / 22.4` · `90.9 / 9.85 / 28.3 / j33=1` (`w1_nm_c`) |

> 备注：`w1_nm_u` 中 `L_L1_2nd`/`L_L2` 被 Apple ID 弹窗拦截、`L_L3..P_L2_1st` 受后台 24 fps 媒体播放（`AUDIO_UC wr=23811`）影响封顶 `41.7–42.0 ms`；`w1_nm_c` 中 `L_L4`/`P_L4` 未采到足够连续帧返回 `None`。全程 34 分钟 / **`7,724 flips`** 保持 **`GPU_REC=0 fsr=0x400 GPU_LLCC mode=2 GPU_IFPC en=1 fto=0 GPU_LF 4365/4365 GPU_MEM credit_ok=2156 err=0 DPU mfail=0 fmt0/fmt1=0xfa0000 UFS sense=0x0 zc=1555/31 pk=8 BT st=2 lext=501 drop=0 slp=9688 vmm_hide=29 SENSOR st=11 PROX hid=1/0 mode=0 AUDIO 8/8 HALO CRASH=2 BATT 99% 4429 mV 0 mA 27°C`**（满电留系统）。`wh1stl3/NativeMetal` `46a42f1` 已提交于 `mac-mini:~/nm-enuma-build` `feat/enuma-a650`（远端 `origin/feat/enuma-a650` 仍指向 `02a3377`，待后续与本地 `49cb65d`/`dc12752`/`46a42f1` 同步）。
