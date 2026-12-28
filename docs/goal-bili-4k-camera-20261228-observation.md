# enuma P0 回归清零（#36 / #37）与摄像头 Phase 1/2 真采帧实机验收记录（2026-12-28）

> 设备：Xiaomi Pad 5 Pro 5G (`enuma`, SM8250-AC, iPadOS 17.7.11 `21H461`)，全程仅 `fastboot boot` 临时引导，未刷写 `boot_a`。
> 隐私合规：不含序列号、MAC、SSID、BSSID 或 Apple ID。

## 最终构建产物
- `out/current/bootimg-0.bin`：`182,546,432 B`（`174.09 MiB <= 176 MiB`）
- `SHA-256`：`42E268E05DAA7DB2BE6E5CACFE11A19FA77C608A3B1FD7E8DEFAC12D67AF26E6`
- `wh1stl3/NativeMetal`：本轮未改动（保持 `feat/enuma-a650 @ 46a42f1`；收尾时 `mac-mini` `192.168.1.13:22` 连接超时离线）。

## 1. Wave 1：`#36` 冷启绿帧 / 冻屏 + `#37` 4 KiB 内核内存逻辑
- **冷启首次解码绿帧根治**：`package/video/EnumaVenus.{h,cpp}` 新增 `enuma_venus_dcache_sync_desc()`（`getPhysicalSegment` → `phystokv` → 广播 Inner-Shareable `dc civac` + `dsb sy`），在 `VtHost.cpp` 与 `EnumaVenusMedia.cpp` 替换单核 `dcache_incoherent_io_flush64()`。前序冷启首解 30 fps 连续 900/900 帧实测 `abs_green=0, spikes_dUV_15=0, spikes_dUV_8=0`，`VTPV sess=2 in=652 out=652 dir=1 err=0(0:0)`，`VENUS smmu=0`。
- **关键守护进程与 4K 内核内存水位**：
  - `profiles/enuma/kern-memorystatus-object.py`：新增 `enuma_jetsam_is_protected_proc()` 保护 `amfid`、`backboardd`、`SpringBoard`、`WindowServer`、`runningboardd`、`trustd`、`securityd`、`containermanagerd`、`lsd`、`mediaserverd`、`launchservicesd` 及 Band >= 150 核心进程（`ZoneMapExhaustion` 除外）。
  - `profiles/enuma/vm-compressor-object.py` & `vm-pageout-object.py`：在 `#if !defined(__ARM_16K_PG__)` 下将 thrashing 阈值与自由页水位 ×4，压缩池扩展至 `effective_max_mem = 7.00 GiB`。实机 `COM4 vm` 核验：`VM_4K pg=4096 comp_pool=7511998464 thr=200/80 free_tgt=8000`。
  - `package/storage/EnumaUfsQueueCore.h` & `profiles/enuma/store-ufs.py`：按 4K 最坏碎片（256 段/MiB）将传输上限收紧至 `768 KiB`（192 PRDs）并补齐 `kIOReturnNotAligned` bounce 回退。
  - `profiles/enuma/binding_gpu.py` & `package/gpu/EnumaGpuStage1.cpp`：`dropViews()` 无条件释放映射；`native_adreno_ring_done_lockfree()` 与 `EnumaGpuStage1` 改读 `fp + 1`（GPU 空闲回落 `lvl=1`）。
  - `profiles/enuma/binding_display.py`：将 `noteSurface()` 移至 `gpuWrote()` 成功后，实机 `DISP_SWAP dir9=2034 sw=2035`（精确 1:1，消除轮询重试虚假暴涨）。
  - `package/usb/EnumaUsbCdc.cpp`：修复 `native_adreno_method_stats[20][0]` 越界读，新增只读 `BO_MEM`/`BO_METH`/`BO_SZ`/`BO_OWN`/`IMP_MEM`/`IMP_OWN` 监控入口。
- **偶发 wired 暴涨诚实记录**：在中间测试镜像（`B7B8A427...`）首次 B 站 3 切流中曾复现一次 `wire` 升至 `6.04 GiB`（`fb=6,961`，期间 `amfid` 未被误杀、`CRASH=2`）；随后加装 `BO_OWN` 诊断并在诊断镜像及最终镜像（`42E268E0...`）复测 **B 站 HD 5 切流 + 抖音 3 滑屏**均未再复现：
  - 视频前：`avail=1,320,134`（`5.04 GiB`），`wire=250,818`（`0.96 GiB`）
  - B 站 5 切流后：`avail=1,341,355`（`5.12 GiB`），`wire=228,533`（`0.87 GiB`），`BO_MEM live=38M peak=150M`，`IMP_MEM live=1(16080K)`，`BO_METH free=214/0(0x0)`
  - 抖音 3 滑屏后：`avail=1,322,095`（`5.04 GiB`），`wire=229,709`（`0.88 GiB`），`BO_MEM live=38M`，`IMP_MEM live=1(16080K)`，`BO_METH free=336/0(0x0)`
  - 保留 `COM4 gpu` 中的 `BO_OWN`/`BO_METH` 监控以便后续若再次偶发时即时定位 PID 与错误码。

## 2. Wave 2：`#22` 摄像头 Phase 1/2 真采帧里程碑
- **Phase 1 物理芯片 ID（实机读出，7-bit 地址均为 `0x10`）**：
  - `CAM st=6 rc=0 pm8008=0x512c0000 front=0x885a rear=0x565043 camss=0x00040800 ldo=0x53 rdy=1`
  - 前摄（`CCI1 M1`, `MCLK3 GPIO 97`, `RESET GPIO 109`, `CSIPHY 4`, PM8008 `L1 1.2V + L5 2.8V`）：**OmniVision OV8856** (`0x300B/C = 0x885A`)
  - 后主摄（`CCI0 M0`, `MCLK0 GPIO 94`, `RESET GPIO 93`, `CSIPHY 1`, PM8008 `L2 1.2V + L7 2.8V`）：**OmniVision OV50C40** (`0x300A/B/C = 0x565043`)
- **Phase 2 前摄 OV8856 2-lane `1640×1232` RAW10 真采帧**：
  - 修复 `package/camera/Sm8250Camss.{h,c}` 为真实 SM8250 CSIPHY 3ph-1-0 gen2、CSID-lite480 与 IFE-lite480 偏移量；
  - 新增 `package/camera/Ov8856Init.h`（源自上游 Linux mainline `drivers/media/i2c/ov8856.c` `lane_2_mode_1640x1232` + `mipi_data_rate_lane_2.regs_1`，19.2 MHz MCLK、`720 Mbps/lane`，无专有固件）；
  - `EnumaCameraDriver.cpp` 在 `AppsSmmuLock` 下临时路由 `msm_cam_smmu_ife` SIDs（`0x800/0x801/0x840/0x841`, mask `0x400`）至空闲/共享 bypass CB（严禁触碰 CB4/6/7/8），写入 `pil_cdsp_region@0x87800000` 并严格反向断电；
  - 实机 `COM4 cam`：
    `CAM_CAP st=7 pll0=0xd8800005 refgen=0x00002004 csid=0x20000001 rxirq=0x00000333 pkts=1234 ecc=0x0 crc=0 hdr=0x002b0802 ife=0x10000001 irq=0x00000011 bytes=2466624 mmm=0xff0022 fsr=0x0`
  - 剩余项（已记入 `enuma/ISSUES.md` `#22`）：C5 `EnumaCamera` IOUserClient、C6 `CMIOExtension` 与 C7 `mediaserverd` 绑定 `Camera.app`。

## 3. 主机门禁与整机回归
- **主机门禁**：
  - `package/camera/test_camera.c`：`gcc -fsanitize=address,undefined -Wall -Wextra -Werror -std=c11` 5/5 PASS；`clang -Wall -Wextra -Werror -std=c11` 5/5 PASS。
  - `package/storage/test_ufs_queue.c`：`gcc -fsanitize=address,undefined -Wall -Wextra -Werror -std=c11` 3/3 PASS。
  - `package/video/test_venus.c` + `EnumaVenusCore.c`：`gcc -fsanitize=address,undefined -Wall -Wextra -Werror -std=c11` PASS。
  - `bk check inputs --profile profiles/enuma/profile.json --deny-history`：`484 unique files, 0 failures, 0 historical dependencies` PASS。
  - 零新增 `-Wno-*`，未改动 `UniXNU/` 与 `buildkit/`。
- **整机回归（`42E268E0...`）**：
  - UFS 3.1 31 槽零拷贝：`UFS hci=0x300 hw=0x40020000 sense=0x0 rv=1383/651 zc=1383/31 pk=8`
  - GPU / DPU：`GPU st=10 pub=1 lvl=1 busy=0 err=0`, `GPU_REC n=0`, `fsr=0x400`, `GPU_LLCC mode=2`, `GPU_IFPC en=1 fto=0`, `DPU_DIRECT flips=2034 mfail=0 slow=0 maxus=9957`, `DISP_SWAP dir9=2034 sw=2035`
  - Audio：`AUDIO st=5 amps=8/8 lpass=5 AUDIO_OTP ok=8/8 AUDIO_HALO ok=8/8 fail=0x0 AUDIO_SPIN mode=1 orient=4`
  - BT：`BT st=2 stg=10 err=0 lext=122 drop=0 slp=2243 vmm_hide=25`
  - Crash：`launchd` / `MSUEarlyBootTask` 启动预期退出 + 1 条良性 `CacheDeleteExtensio` check-in timeout；零 `amfid` 误杀、零冻屏。
  - 电池：`100% 4463 mV -11 mA 29°C chgr=0x47`（满电停充）。
  - 120s 熄屏深度睡眠 + 3× 唤醒：`flips=2034 -> 2034`（零抖动）、`SOC 100%, 4463 → 4470 mV, -11 → 0 mA, 29°C, chgr=0x47`；3× 唤醒/熄屏 3/3 正常（`lvl=1071 ↔ 0`, `flips=2388 mfail=0`, `DISP_SWAP dir9=2388 sw=2389`），满电零净放电留系统。
