# Wave 1–3 推进观察记录（2026-12-28）

设备：Xiaomi Pad 5 Pro 5G（`enuma` / SM8250-AC / iPadOS 17.7.11 `21H461`，`arm64`，4 KiB 页）。
镜像：`out/current/bootimg-0.bin` = `182,546,432` B（`174.09 MiB <= 176 MiB`），全程仅 `fastboot boot` 临时引导（未刷写 `boot_a`）。

## 1. Wave 1（提交 `851ed38`）
- **`#44` 微信 4K 跳板补丁**：修复 `profiles/enuma/ubc-object.py` 中 `#if PAGE_SIZE == 4096` 恒假、`written++` 未递增与缺乏遥测的问题；在 `package/fairplay/hakios_fairplay.c` 解密路径增加 `hakios_fp_maybe_patch_wechat()`（默认 `enuma-wechat-tramp4k=1`）；补齐 `test_wechat_tramp4k` 用例。实机微滑启动 `WeChat pid=338` 存活零闪退。
- **`#50` 多任务卡片全黑/全白（SplashBoard 0 字节 PNG）**：确认非加密 Data 卷（`MNT_CPROTECT=0`）上 `F_SETPROTECTIONCLASS` 返回 `EPERM`，导致 `SplashBoard` 跳过 `write()`。已在 `profiles/enuma/kern-descrip-object.py` 与 `vfs-attrlist-object.py` 兼容 `EPERM`/`EINVAL`/`ENOTSUP`/`EOPNOTSUPP`。实机复测设置 App 快照落盘为 `321,755` B（全尺寸）与 `52,047` B（缩略图），画面清晰完整。
- **`#22` `Camera.app` 桌面图标恢复与采帧验证**：在 `EnumaCameraDriver.cpp` 同步发布 `/arm-io/isp`（`camera-front = <u32 1>`）并递增 MG 缓存标记 `v4 → v5`。实机桌面第 2 页第 5 行第 1 列可见「相机」图标；从桌面启动后实测 `CAM st=6 rc=0 front=0x885a rear=0x565043 ldo=0x53 rdy=1`、`CAM_CAP st=7 pkts=1234 ecc=0x0 crc=0 bytes=2465536 fsr=0x0`、`CAM_C5 svc=1 r4=0x73 r6=0x0`，零闪退（`CRASH total=2`）。

## 2. Wave 2（提交 `4e0a924`；`NativeMetal` `aebaa40`）
- **`#47` 上游 `NativeMetal` `4c7f132` A650 hang 二分修复**：`nm-no-pso-cache=1` 双启全过锁定 PR `#137` `pso-v1` 热缓存重载为唯一根因。已在 `wh1stl3/NativeMetal`（`feat/enuma-a650 @ aebaa40`）对 A650（`0x0605xxxx`）默认关闭 `pso-v1` 磁盘缓存（保留 `NATIVE_METAL_FORCE_A650_PSO_CACHE=1` 调试开关），并新增 `pm4-a650/tests/test_pso_sds_roundtrip.cpp`（ASan/UBSan PASS）。2/2 验收门禁通过：
  - Gate #1：`GPU_JOB n=396`、`GPU_REC n=0`、`CRASH=2`、`avg=118.0 fps (8.46 ms)`、`p50=8.33 ms`、`p95=9.32 ms`、`p99=11.71 ms`、`jank33=0`。
  - Gate #2：`GPU_JOB n=586`、`GPU_REC n=0`、`CRASH=2`、`avg=114.2 fps (8.75 ms)`、`p50=8.33 ms`、`p95=10.48 ms`、`p99=16.91 ms`、`jank33=1`。
- **`#40` 剥离 `DEVELOPMENT` 热路径开销 + ARMv8.2-A LSE**：新增 `patches/xnu/enuma-perf-strip-dev-lse.patch`（移除 `iokitstats`/`iotracking`/`config_iotrace`/`importance_trace`/`ubsan_minimal`，启用 `config_skip_precise_user_kernel_time` 与 `-march=armv8.2-a` LSE 原子指令，不开启 ARMv8.4 `FEAT_TLBIRANGE`）。实机首启稳定，`T=36/33/25 °C`、`GPU_REC n=0`。
- **`#42` 转场动画量化对比**：设置 App 开合与滑动转场由 `p99=75.00 ms, >33.3ms=13` 改善至 **`avg=102.3 fps (9.77 ms), p50=8.33 ms, p95=16.84 ms, p99=25.23 ms, >33.3ms=2`**。

## 3. Wave 3（提交 `1326afa`）
- **`#46` UFS 3.1 只读测速基准与 `UTRIACR` 实测取证**：
  - 在 `store-ufs.py` 移除无用 `kReadvSlots=8`，新增 `DME_GET` 链路遥测、`UTRIACR (0x4C)` 聚合逻辑与纯只读 `enuma_ufs_bench_run`（`COM4 ufs-bench`），并在 `store-ramblock.py` 将 `kStagePool 16→24`、`kReadExtra 3→15`、`kDirectMaxExtra 7→15`。
  - **关键实测发现**：开启 `enuma-ufs-ia=1`（ISR 内写 `UTRIACR CTR` 复位）在 SM8250 UFSHCI 3.0 上会触发 SPI 297 中断放大（启动 `158,162` 中断 / `22,855` ops，稳态最终 `291,210 / 77,701 = 3.75×/op`）。改为默认 **`enuma-ufs-ia=0`** 后中断比恢复至 **`0.94×/op`**（`zc=30,589 / irq=28,870`），且 4K 随机读性能显著提升。
  - `COM4 ufs-bench`（`ok=1`, `110 ms`, `enuma-ufs-ia=0`）：
    - 顺序 64 KiB QD=1：`520.1 MB/s`（`ia=1` 时 `641.0 MB/s`）
    - 顺序 64 KiB QD=8：`678.0 MB/s`（`ia=1` 时 `778.7 MB/s`）
    - 随机 4 KiB QD=1：**`12,380 IOPS (80 us)`**
    - 随机 4 KiB QD=16：**`70,495 IOPS (275.3 MB/s)`**
  - `UFS_LINK mask=0x0`：`enumaUfsDmeGet` 未读出链路档位（后续需排查 `HCS.UCRDY` / `IS.UCCS` 轮询时机）。
- **`#48` 两阶段开机耗时实测**（`COM4 boot-timing`，`BOOT_T0_MS` 墙钟基准）：
  - `fastboot boot` → `COM4_READY`：**`29.8s`**（`xnu_up=44.7s`，`BM USB_CDC_READY=41.3s`；`ia=0` 复测 `COM4_READY=22.6s`，`BM USB_CDC_READY=39.0s`）。
  - `COM4_READY` → `FLIP_4`（Apple Logo 阶段）：**`43.1s`**（墙钟总计 `72.9s`；`xnu_up=87.7s`）。
- **`#49` 抖音冷启动**：本轮自动化微滑（`swipe 1280 844`）未触发 GPU job 增量（`+0`），未产生新闪退（`CRASH total=2`），待人工或精准坐标复测。

## 4. 验证门禁
- `scripts/run_host_c_tests.sh`：**PASS=24 FAIL=0**（`-Wall -Wextra -Werror` + ASan/UBSan）。
- `bk check inputs --profile profiles/enuma/profile.json --deny-history`：**PASS**（501 unique files, 0 failures, 0 historical deps）。
- `bootimg-0.bin`：`182,546,432` B（`174.09 MiB <= 176 MiB`）。
