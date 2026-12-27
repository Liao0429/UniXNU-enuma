# enuma OEM 中断唤醒源、`'ashd'` 方向拉取、高帧率 Venus 硬解与 LaunchServices 专项验收（2026-12-28）

> 状态：`self-checked`；仅 `fastboot -s <enuma-serial> boot` 临时引导，未刷写 `boot_a`；未改动 `#4`（外放破音）与 `#6`（64B 短黑条）；保持 `#28`（`vm_compressor=2`）、`#27`（120Hz/NativeMetal）与 `#29`（7,645 条着色器缓存）零回归。

## 1. Wave 1 — `#30` 横持开机方向丢失根治（Apple 原厂 `'ashd'` 拉取策略）

- **改动**（`package/sensors/NativeHidSensors.cpp`）：
  - 实现 `EnumaSensorSpuClient : public IOUserClient`（`'ashd'` `0x61736864`）：`selector 4/5` open/close、`selector 6` 支持 3B 配置与 1B→10B `[cmd, lastOrient, 8B LE tsTicks]` 回复并触发清 0→置位上升沿 `replayOrientationNow()`；
  - 针对 `21H461` `CoreMotion`（`sub_193e98f60`）与 `attachOrientTimestampChild` 的二进制核查，统一使用 **`mach_absolute_time()` ticks（19.2 MHz）** 与偶/奇 seqlock `OrientCache`（不照抄 `nuwa`/`fuxi` 微秒单位）；
  - 在 `IOHIDDevice::start(provider)` 前发布 `IOCFPlugInTypes`（`7ACF5332-...` → `AppleSPU.kext/PlugIns/AppleSPULib.plugin`）与 `NativeSandboxGrantProcess="*"`，保持 `Transport="SLPI"`；
  - `sensorMode == 3` 缓存 `lastOrient`/`hasOrient`/`orientDelivered` 绝不丢弃，`bound == true` 后停止 `tick()` 定时重排（0 Hz 兼容 Wave 2）。
- **实机验证**：
  - `SENSOR st=11 err=0 rdy=1 frpc=1(2492) qrtr=1(9732) accel=977,20,-191 orient=4 hid=31/1/0 frpc_err=0`；
  - `COM4 orient 1/3/auto` 全部 `ORIENT_OK rc=0`（`orient 3` 后 GPU 立即 `busy=963` 响应旋转）；
  - `DPU_DIRECT flips=160 map=5 mfail=0 slow=0`、`GPU_LLCC mode=2`、`GPU_IFPC en=1 fto=0`、`GPU_REC=0`、`fsr=0x400`、`CRASH=2`（0 运行时崩溃）。
  - 注：首次引导触发已知 `#21` 偶发早启回落 `fastboot`，二次引导正常进入系统；当晚室内全暗导致 ALS=0 自动压暗至 `KTZ8866 lvl=2`，后续亮灯/补光下可再用 `webcam` 复核横屏视觉。

## 2. Wave 2 — `#11` 4 类非 OEM 轮询/唤醒源改中断 + 整芯片休眠收敛

- **改动**：
  - `package/power/EnumaPowerControl.cpp`：新增共享 **SPMI v5 PIC 分发器**（PDC pin 1 → `GIC INTID 513` level-high，`intr=0x0E700000`，EE0 owner mask + 64 次虚假中断风暴保护，ISR 内绝不持 `IOLock` / 不做 SPMI 总线 I/O），导出 `enuma_spmi_irq_register()` / `enuma_spmi_irq_enable()`；`hw_wdog_worker` 熄屏无 USB 活跃放宽至 `8000ms`。
  - `package/touch/EnumaButtonsDriver.cpp`：等待 `enuma_spmi_irq_diag[0]==1` 后注册 `PON`/`VOL_UP` SPMI PIC 中断，空闲 0 Hz（5s 兜底），按下/去抖切回 `10ms`（`test_buttons` 7/7 PASS）。
  - `package/power/EnumaBattery.cpp`：`fastchgThreadLoop` 等 `enuma_spmi_irq_diag[0]==1` 后注册 `USBIN`/`TYPEC`/`PDPHY` 中断，空闲 `30000ms` 阻塞等待（保留 500ms 拔线去抖与 250ms PPS WDT，`test_fastchg` 28/28 PASS）；`pollBattery()` 熄屏且 `!important_changed` 不再每 30s 强推 `updateStatus()`，未充电且 `soc > 20%` 时定时器放宽至 `60000ms`。
  - `package/sensors/EnumaSlpiProbe.cpp` + `EnumaQrtrCore.h`：注册 `qcom,ipcc@408000` 共享 `INTID 261`（仅使能 SLPI client 4 sig 0/2），`slpiBackgroundLoop` 改中断唤醒（`2ms`/`5000ms` 兜底）；新增 `enuma_sns_build_disable_req_pb()`（`msg_id=10`）与 `enuma_slpi_standby_notify()`（翻转 SMP2P `sleepstate` `0x1000`/`0x1001`）；放宽 `device_orient` 门控在 `!g.sensors[0].streaming` 时保持 `#30` 常驻 on-change。
  - `package/sensors/NativeHidSensors.cpp`：ALS `alsAction()` 改阈值变化推送（`0 <-> >0` 或 `>= max(2, prev/10)`）并原子化 `gAlsDataRingIdx`；绑定且完成首推后停表（0 Hz）。
  - `package/touch/EnumaTouchDriver.cpp` + `EnumaBacklight.cpp` + `EnumaDpuSmmu.cpp`：GPIO 39 → PDC pin 73 → `GIC INTID 585` 上升沿中断；熄屏彻底 0 Hz（零 SPI、屏蔽 IRQ、绝不下发 NT36523 深睡 `0x11`），由 `EnumaBacklight` 与 `sheng_display_standby_notify(false)` 双重 `enuma_touch_wake()` 唤醒；`EnumaBacklight::workerLoop` 非渐变期停表 0 Hz。
  - `package/power/EnumaCpuFreq.cpp`：熄屏 `poll_ms` `250ms → 5000ms`。
  - `package/gpu/EnumaGpuStage1.cpp`：熄屏且 `inflight==0` 时跳过 1s `g_gpu_win` GX RBBM 读并放宽 `sleep_ms` 至 `2000ms`。
- **实机验证**（`bootimg-0.bin` `174.09 MiB`，一次引导成功）：
  - `COM4_OPEN_S=5.53s`、`FLIPS4_S=52.93s`；
  - **120s 熄屏静置充电电流**：`t+30s: +360 mA (4453 mV, 25°C)`、`t+60s: +311 mA (4456 mV, 25°C)`、`t+90s: +110 mA (4432 mV, 26°C)`、`t+120s: +340 mA (4456 mV, 26°C, SOC 96% → 97%)`——较此前静置 `+165.8 mA` **净补电翻倍（约降耗 ~0.75 W）**，机身 `25–26°C`；
  - **3× 熄屏/亮屏唤醒**：`BL_WAKE n=1/2/3` 3/3 秒醒，`DPU_DIRECT flips=459 mfail=0 slow=0`、`TOUCH st=6 rc=0 edge=1/0`、`BTN ev=14 err=0`、`GPU_IFPC en=1 ctrl=0x9c40401 fto=0`、`GPU_REC=0`、`fsr=0x400`、`GPU_LLCC mode=2`、`GPU_LF 171/171`、`SENSOR st=11 err=0 orient=4`。

## 3. Wave 3 — `#31` 高帧率（60/120fps / 4K60）视频硬解优化

- **改动（内核 + `wh1stl3/NativeMetal` `feat/enuma-a650 @ dc12752`）**：
  - `EnumaVenus.h/.cpp`：`venus_irq_isr` 无竞态唤醒 `rx_dispatcher_thread`；`enuma_venus_read_msg()` 读空后重设 `mq->rx_req = 1u` 防漏连续中断；`kVenusIovaL2Count` 由 `128`（256 MiB）扩至 **`208`（416 MiB）**；新增 SM8250-AC `enuma_venus_set_opp()`（实板最高 **`OPP3 = 444 MHz MVS0 / PLL0 1332 MHz`**，复用 `Sm8250LpassAudio.c` `cmd-db` ARC `hlvl` 索引与 `APPS_RSC_DRV2` TCS0 顺序投票 `mx.lvl` + `mmcx.lvl >= NOM 0x100`，支持 `enuma-venus-opp` 兜底）。
  - `EnumaVenusMedia.cpp`：`rx_dispatcher_thread` 活跃期 `enuma_venus_wait_rx(5u)`、空闲期 0 Hz；`>=1080p` 默认开 `work_mode=2`（`enuma-venus-wm2=1`，保持 `OUTPUT_ORDER_DECODE`）并下发 `HFI_PROPERTY_CONFIG_FRAME_RATE`（`0x2001` Q16.16）；高分辨率开播升 `OPP3`、全关回落 `OPP0`。
  - `VtHost.cpp`：`OutputBuffers 4 → 8`、`AsyncInFlight 3 → 6`、`MaxSyncReplies 8 → 16`；`>1080p` 动态限 `CaptureInFlight4K = 8`（`<=1080p` 保持 `16`）。
  - `wh1stl3/NativeMetal`（`feat/enuma-a650 @ dc12752`，`CDHash=151ecc804de8fe65e9ea5c624b246ea5fc64c8b9`，保留 `32 MiB` 7,645 条 `air-cache.nmpack`）：`descriptors_a740.cpp` 恢复 `420V/420F/P010` TPL1 双平面默认 swizzle；`NativeAdrenoMetalV2.mm` 对 64B 对齐 `540/543` 恢复 `bindBiPlanarYCbCr = YES` 零拷贝硬件采样，并对 8-bit BT.709 `NV12→BGRA8` 路径实现 **ARM64 NEON 16 像素/迭代向量化**（`vld1q_u8`/`vld2_u8`/`vst4q_u8`）。
  - 声明式重包：`gpuaddon-nativemetal.bin`（`33,671,640 B`, 53 entries）、`owner-trust-nativemetal.bundle`（`62,584 B`, `macho=32/32 sig=1/1 extra=17/17 OK`）。
- **验证状态**：`test_venus` GCC ASan+UBSan PASS；整合镜像启动稳态通过（`GPU st=10 err=0 fsr=0x400 GPU_LLCC mode=2 GPU_IFPC en=1 fto=0 DPU mfail=0 CRASH=2`）。待人工在平板打开 B 站实播 `1080p60` / `4K60` 免费视频确认零绿帧/零卡死/零 `smmu` fault。

## 4. Wave 4 — `#7` LaunchServices Stage 1

- **改动**：
  - `profiles/enuma/package.py`：移除历史遗留的 `LS_CONTAINER_WAIT_TEXT_FIXUP`（此前直接 NOP 了 `lsd` 等待 `installd` 容器注册的 `dispatch_semaphore_wait`）。
  - `scripts/icloud/enuma-ls-sync.m`：去掉 `kWaits[]={20,25,...}` 盲等与 185 目录全扫，改探测 `applicationIsInstalled:@"com.apple.Preferences"` + 直接 `resolveDataContainerViaMCM(bid)`，并补读 `<BundleContainer>/iTunesMetadata.plist`。
- **实机验证**：
  - 移除 `LS_CONTAINER_WAIT_TEXT_FIXUP` 后 `COM4_OPEN_S=13.60s`、`FLIPS4_S=61.90s`、`CRASH=2`——**无任何 `lsd` 死等或 `SpringBoard` 崩溃**；`BATT_FG m_mv=4454 m_ma=+391 m_soc=96% m_t=25°C`（稳定正充）。
  - 剩余项：需在 `mac-mini` 重编并部署新版 `enuma-ls-sync` + `UniXNUAppSync.dylib`（补类方法 hook 与 `application-identifier`），实测冷启 `found=N installed=N registered=0` 与 App Store 「打开」按钮，并视需要推进 Stage 2 移除 `appsync-coreservices`/`icloud-apps` `bindfs` 与 `.csstore` 持久化验证。

## 5. 最终全量门禁汇总

- `EnumaSensorsTest`: PASS (GCC ASan+UBSan)
- `test_buttons.c`: 7/7 PASS (GCC ASan+UBSan)
- `test_fastchg.c`: 28/28 PASS (GCC ASan+UBSan)
- `test_venus.c`: PASS (GCC ASan+UBSan)
- `bk check inputs --deny-history`: `465 unique files, 0 failures, 0 historical dependencies, PASS inputs`
- `test_enuma_adt_gate.py`: `10/10 OK`
- `test_enuma_icloud_stage1.py`: `2/2 OK`
- 镜像体积：`out/current/bootimg-0.bin` = `182,546,432 B`（**`174.09 MiB <= 176 MiB`**）
- 电量安全收尾：`96%, 4454 mV, +391 mA, 25°C`（稳定正充，留系统运行）
