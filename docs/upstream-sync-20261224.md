# enuma 上游对齐与择优替换记录（2026-12-24）

> 目标：在保持 `enuma` 既有稳定能力（A77 大核 `armcpu-edge=1`、SM8250 DPU 6.0 UBWC 4.0、两档 120/60/30 Hz VBlank、`COM4 snap` 零丢包 CRC32、UFS 4 槽并发、8×CS35L41 音频与 15s 保活、SLPI 4 类传感器与自动亮度、4 ms Wi-Fi、99% 稳态充电、温和触摸提频、`boot_a` 不动）零回归前提下，分 Batch A（核心驱动与套件）和 Batch B（`NativeMetal`）推进至最新官方 `UniXNU` 主干并择优替换本地冗余补丁。

- 回退锚点：`out/boot-v0025-rollback-anchor.img`（`182,546,432 B` / `174.09 MiB`）

## 重叠模块与择优替换评估表

| 模块 | 当前锁定 | 官方最新 HEAD | 新增提交摘要 | 评估结论 |
| --- | --- | --- | --- | --- |
| `drivers/RamBlock` | `847e7207` | `847e7207` | 0 commits（完全一致） | 保持不动 |
| `kits/ArmSmmu4K` | `07cc0d00` | `caa70b01` | +2：2 MiB L2 块、64 KiB L3 contiguous、单趟发布 | **推进（Batch A）** |
| `kits/XnuPrelink` | `f1d80d37` | `0ac4483f` | +21：动态 16K/4K 对齐、裁剪闭包外 `IOKitPersonalities`、`__DATA` 放置修复 | **推进（Batch A）** |
| `drivers/ArmCpu` | `d6063448` | `3c8744fc` | +7：16 核槽、防 IRQ 风暴保护、`#15` 默认开启 `armcpu-spi-ipi=1` | **推进（Batch A）**，注意核验 SM8250-AC 下 `armcpu-spi-ipi` 行为 |
| `drivers/GopFramebuffer` | `85d08736` | `06b3fbf5` | +10：原生 UBWC 4.0 companion/scanout hooks、`protectionBits=0`、4 层 DPU 前端 | **推进（Batch A）**，保留 `enuma` `COM4 snap` 线性 hold 与 VBlank 分频 |
| `drivers/Adreno740` | `5c79c4f4` | `7bc4d61c` | 上游 A740 演进 | **推进（Batch A）**，保留 A650/SM8250-AC 专属 `DPUQ/UBWC/UBW4` 与 `NativeSandboxGrantProcess="*"` |
| `drivers/DarwinBoot` | `59fcf5d4` | `28bf7aea` | +7：16K 对齐、`ExitBootServices` 加固、32 MiB 基址对齐 | **推进（Batch A）**，保留 `enuma` 4 KiB 兼容与高址 DRAM 采纳 |
| `NativeMetal` | `v0025` 本地分支 | `349bfcfe` | 含 PR #111 `ca-triple-buffer` 默认开启、PR #114/#115 `air-cache` 修复及上游优化 | **推进（Batch B）**，删除已被上游吸收的 `0025` 及重合补丁，仅留 A650 最小补丁集 |

## 同步前基线（`v0025`，`8afcf19`，`<enuma-serial>`）

| 指标 | `v0025` 基线 |
| --- | --- |
| `bootimg-0.bin` | `182,546,432 B`（`174.09 MiB`） |
| `GPU` | `st=10 pub=1 ok=294 err=0 fsr=0x400 rbbm=0x1 GPU_REC n=0 sub5=0 sub19=896 wait6=897` |
| `DPU` | `VIG0=0xc2014000/0xc4014000`（UBWC 4.0）、`flips=784 mfail=0 slow=0 maxus=9598` |
| `COM4 snap` | `471,584 B` / `CRC32 MATCH=True` |
| `CRASH` | `total=4`（`launchd`/`MSUEarlyBootTask`/`destinationd`/`MTLAssetUpgraderD`，0 AMFI / 0 `AegirPoster` / 0 沙盒） |
| `TOUCH` / `SENSOR` | `TOUCH st=6 rc=0`、`SENSOR st=11 err=0 als_mlux=34900`（自动亮度开关已开启） |
| `USB` / `BATT` | `rst=1 disc=0 vd=0`、`unplug=0 plug=0 apsd_rerun=0` |
| `Wi-Fi` / `AUDIO` / `UFS` | `1200.9 Mbps txdrop=0`、`st=5 amps=8/8`、`hci=0x300 fua=0 s35=2385/0 sense=0x0` |
| 温控（空闲） | `silver=35.7C gp=41.1C gpu=33.1C batt=26.0C th=0` |
