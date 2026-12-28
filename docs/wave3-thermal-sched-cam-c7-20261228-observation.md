# Wave 3 Observation — `#40` 六档平滑热控 / `heavy_framing` / 调度策略 + `#22` 摄像头 C7 Hook 加固（2026-12-28）

## 改动摘要
1. **`#40` CPU/GPU 调度与六档平滑热控**：
   - 新增纯 C11 无锁策略头 `package/power/EnumaSchedPolicy.h` 与主机单测 `package/power/test_sched_policy.c`（双门控 Prime 7 升迁、暗屏硬隔离、BG/UT 隔离、`heavy_framing` 滤波、8 槽 seqlock GPU 渲染租约、32 槽连接类 TG 精确匹配）。
   - 升级 `package/power/EnumaThermal.{h,cpp}` / `EnumaThermalCore.c` / `test_thermal.c` 为 **6 档（L0..L5）平滑热控**：L1（`74 °C`）先收紧 Silver/Prime 睿频保 GPU `lvl 6` 稳帧；L2..L4 通过 `500 ms ±1 OPP` 滑翔器驱动 `enuma_thermal_gpu_cap`；L5（`98 °C` / 电池 `50 °C`）零延迟直切最低档并禁 boost。
   - 接入 `package/power/EnumaCpuFreq.cpp`：`enuma_sched_panel_dark`（暗屏硬清零 `compute_burst`）、`enuma_sched_compute_burst_ns`（连续 `5 × 8 ms = 40 ms` 饱和续期 `300 ms`）以及 `enuma_cpufreq_heavy_framing()` 避免轻负载误把 Prime 钉在高频。
   - 保持 `enuma-gpu-ifpc=0`（缺原厂 A650 `pwrup_reglist`）；`air-cache.nmpack` 已预编译 167 `.metallib`（7,645 条 shader）。
2. **`#22` 摄像头 C7 (`scripts/camera/enuma_cam_hook.m`)**：
   - 修复上报时机：由单次 `sleep(10)` 改为后台有限次轮询（`60 × 2s`），`EnumaCamera` 打开上报 `r4..7` 后立即退出。
   - 补齐 `_dyld_register_func_for_add_image` 延迟挂接，移除 `21H461` 上不存在的 `_registerCMIOExtensionDevice:`，改为 hook 实证存在的 `_updateCMIOExtensionDevices` 与 `_handleCMIOExtensionDevicesChangedNotification:`（含 `#include <stdatomic.h>`）。
   - 在 `mac-mini` 编译（`-Wall -Wextra -Werror`）并 4 KiB 签名（`CDHash=7273c6690583a2fb17cd0b29959b6519c983c824`），经 `assemble_rootfs_overlay.py` 重打包并打入镜像。

## 实机验收与量化对比
- 主机 C 单测：`scripts/run_host_c_tests.sh` **22/22 PASS**（ASan+UBSan `-Wall -Wextra -Werror`，含 `test_sched_policy` 与新增 `test_gpu_glide`）。
- 输入门禁：`bk check inputs --profile profiles/enuma/profile.json --deny-history` **487 unique files, 0 failures, PASS**。
- 镜像：`out/current/bootimg-0.bin` `182,546,432 B`（`174.09 MiB <= 176 MiB`），`xnu-objects` 与 `store-ufs` 全命中缓存。
- `fastboot boot` 实机遥测（`COM4`）：
  - `TEMP active=1 th=0 tr=0 v0=0xffff v1=0x1ff | silver=46.5C gp=48.8C gpu=40.1C ddr=41.6C wlan=37.7C soc_max=48.8C batt=26.0C | cap cpu=0/0/0M gpu=7 boost=1 fcc=0`（25 路 TSENS 全有效）。
  - **轻载/闲置对比（`heavy_framing` 生效）**：
    - Wave 1/2：`CPU=1804/2419/3187 L3=1612 | T=48/40/26`
    - Wave 3：`CPU=1075/710..1056/844..960 L3=1017 | T=36/32/26`（Prime 闲置频率从 `3187 MHz` 降至 `844..960 MHz`，CPU 温度直降 ~`12 °C`，GPU 直降 ~`8 °C`）。
  - **无回归核查**：`UFS hci=0x300 hw=0x40020000 fua=0 s35=232/0 sense=0x0 rv=795/365 zc=34238/31 pk=4 irq=1/33305 slp=4085 pkb=5 wzc=6492 bnc=1`；`GPU st=10 pub=1 lvl=1 err=0 rc=0`；`CRASH=2`；电池 `m_soc=100% m_ma=0 mA`。
- **待人工/后续复核项**：
  - `#40`：待人工在平板跑分 App（AnTuTu / Geekbench 6 / 3DMark）记录优化后总分基线；`tg-iso-objects.py` / `sched-prim-object.py` 叶对象挂接与 120s 熄屏深度睡眠复测待下轮推进。
  - `#22`：待解锁屏幕使 `flips >= 15` 后通过 `COM4 cam` 读取 C7 `r4..7` 实证 `IOServiceOpen` 返回码与 `BWFigCaptureDeviceVendor` 命中，再继续内置前摄重映射。
  - `#38`：待人工复核横屏 `1280pt`、`.?123` 与 Emoji 切层后关闭。
