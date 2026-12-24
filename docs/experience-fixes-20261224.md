# enuma 体验与调试问题修复验收记录（2026-12-24）

基线与设备：`<enuma-serial>`（Xiaomi Pad 5 Pro 5G，SM8250-AC / Adreno 650，iPadOS 17.7.11 21H461，pure `arm64`，`boot_a` 保持未刷写）。
最终验证镜像：`UniXNU-enuma/out/current/bootimg-0.bin`（`182,546,432 B` / `174.09 MiB`，距 `201,326,592 B` 槽位余 `17.91 MiB`）。

## 提交清单（`UniXNU-enuma` `main`）

| Commit | 模块 | 摘要 |
| --- | --- | --- |
| `cae183a` | power, usb | 98–99% `TERMINATE` 充电状态防跳变（`!full_in` 返回 `full=0, raw_chg=1`，`soc_pct >= 99` 抑制 60s 踢醒）；`usb_st_pre >= 4` 屏蔽 PC USB 期 `APSD_RERUN`；拔线消抖 2→4 tick；新增 `rst/disc/vd` 与 `TOUCH` 诊断字段 |
| `93df8d6` | wifi, cpufreq | 导出 `enuma_wifi_last_io_ns`，Wi-Fi 突发让出阈值 `2ms -> 8ms`；Wi-Fi 活跃 500ms 内禁止 `bright_idle_drop`；`boost_ms` `600 -> 1200ms`，触摸后 3s 内 UFS I/O 突发 `>= 4` 触发 `1500ms` `launch_boost` |
| `891c0cd` | display, gpu | 新增 `enuma_dpu_set_slot_ubwc` / `enuma_dpu_snapshot_get_ubwc_info` 及 NativeMetal v0022 补丁框架 |
| `f7adf75` | hid | 回退 `v164/v165` `NativeHidInput` 变更至 `v129`（`ff596d6e`）版本，恢复触摸 |
| `6db5b8f` | audio | CS35L41 功放空闲保持时间 `4000ms -> 15000ms`，避免锁屏/解锁短音效被过早下电截断或音量起伏 |
| `7a1b559` | gpu | 修正 NativeMetal A650 `FMT6_R8_G8B8_2PLANE_420_UNORM`（`NM_FMT_YCBCR_420V`/`420F`）：保持 `swap = WZYX`，在 `format_default_swizzle()` 将输出映射为 `(Z, X, Y, ONE)`（`R=Cr, G=Y, B=Cb, A=1`），消除偏红紫/偏绿 |

## 主机单测与打包修复

- `test_fastchg`：14/14 PASS（ASan+UBSan）
- `test_dwc3`：PASS（ASan+UBSan）
- `test_wifi`：18/18 PASS；`test_wifi_tlv`：5/5 PASS
- `gpuaddon-nativemetal.bin` 重包要点：基于 `v107.bak`（保留 `locationd`、`bluetoothd`、`appsync`、`icloud`、`slpi` 等 55 项与对应 `owner-trust-nativemetal.bundle`），并移除 `firmware/adsp/adsp.mbn`（改从 UFS LUN 4 `modem_a`/`modem_b` 只读加载，符合 `v114` 瘦身）；重包后 `30,464,656 B`（`29.05 MiB`），`bootimg-0.bin` 为 `182,546,432 B`（`174.09 MiB`）。
- NativeMetal v0022b `NativeAdrenoMetal.bundle` 在 `macos-vm` 使用 pure `arm64` Mesa 静态库构建并 4 KiB 签名（`CDHash=93d3d05f270751b066967e133c308f209b71d921`）。

## 实机 `COM4` 验收数据（`fastboot boot`）

- **启动与崩溃**：`CRASH total=2 captured=2`（仅 `launchd` 与 `MSUEarlyBootTask` `rv=0x1`），**0** `locationd`/`bluetoothd` `sig=9 code=0x8` AMFI 崩溃。
- **触摸与显示**：`TOUCH st=6 rc=0 d2=0xfffdfd d3=0x1a0b ... edge=1/0`（用户实测已恢复）；`DPU_DIRECT flips=4 map=2 mfail=0`、`DPU_VB reg=1 irqs=4 stray=0 rc=0x0`。
- **GPU（NativeMetal v0022b）**：`GPU st=10 pub=1 ok=17 err=0 rc=0`、`fsr=0x400 rbbm=0x1`、`GPU_REC n=0`、`GPU_METH sub5=0 sub19=4 wait6=4 stat8=2`。
- **USB `COM4` 与供电**：`rst=1 disc=0 vd=0`；`BATT_HW ext=1 raw_usbin=1 pc_usb=1 usb_st=5 unplug=0 plug=0 apsd_rerun=0`、`m_soc=100 m_mv=4461 m_ma=0`。
  - 此前 `cae183a` 已完成 5 分钟 `COM4` 连续压测：`311.2s / 60 samples / 0 errors`，`unique_rst=1, disc=0, vd=0, unplug=0, plug=0, apsd_rerun=0`。
- **Wi-Fi**：`st=3 err=0 nw_stg=4 sta=6 msi=945(att=1,rc=0) dma=42576K/42576K(fail=0)`、`en0=1 ip=192.168.1.15 freq=5200 rssi=-34 rate=1200.9 txdrop=0`。
- **音频（UFS LUN 4 `adsp.mbn`）**：`AUDIO st=5 amps=8/8 amp_rc=0 lpass=5 lpass_rc=0`、`AUDIO_OTP ok=8/8`、`AUDIO_UC open=1 clk=1`、`AUDIO_PIL sub=12`。
- **温控**：`T=48/42/27 th=0`。

## 备注与待用户肉眼/实耳确认

- 系统截屏本身正常；竖条纹来源于 `COM4 snap` 直接读取 Qualcomm UBWC 4.0 压缩页（[EnumaUsbCdc.cpp](file:///d:/Code/PortingiOS/enuma/UniXNU-enuma/package/usb/EnumaUsbCdc.cpp) `handle_snap_cmd()` 目前虽调用 `enuma_dpu_snapshot_get_ubwc_info()`，但未做线性副本或 GPU/DPU WB 解压，纯 C CPU 端解码方案已废弃）。
- **Wi-Fi 5 轮稳定性与延迟测试（主机 → `192.168.1.15`，`ping -n 40 -l 1400`，共 200 包，运行于 +883s ~ +1092s）**：
  | 轮次 | 丢包 | min / avg / max (ms) | `scans` 变化 | `rate` / `txdrop` / `dma fail` |
  | --- | --- | --- | --- | --- |
  | R1 | 0/40 (0%) | `4 / 7 / 55` | `13 → 14`（后台扫描） | `1200.9 Mbps / 0 / 0` |
  | R2 | 0/40 (0%) | `4 / 4 / 6` | `14 → 14`（无扫描） | `1200.9 Mbps / 0 / 0` |
  | R3 | 0/40 (0%) | `4 / 9 / 116` | `14 → 15`（后台扫描） | `1200.9 Mbps / 0 / 0` |
  | R4 | 0/40 (0%) | `4 / 4 / 7` | `15 → 15`（无扫描） | `1200.9 Mbps / 0 / 0` |
  | R5 | 0/40 (0%) | `4 / 11 / 154` | `15 → 16`（后台扫描） | `1200.9 Mbps / 0 / 0` |
  - 结论：无扫描轮次稳定 `4ms avg / 6–7ms max`、0% 丢包、`txdrop=0`、`dma fail=0`；延迟尖峰（55–154ms）与 `wifid` 触发的后台信道扫描（`scans` 自增）100% 对应（离信道驻留）。
- **长稳与唤醒复核（+1124s / 18.7 分钟）**：
  - `USB rst=1 disc=0 vd=0`、`BATT unplug=0 plug=0 apsd_rerun=0`、`T=34/33/26°C th=0`；
  - `key home 80` 立即拉起全频 `CPU=1804/2419/3187 L3=1612 | GPU lvl=7 | DPU_DIRECT flips=105→492 mfail=0 | GPU_LF hits=228/228 | GPU_REC n=0`，随后自动回落 `CPU=403/825/844 L3=403 | GPU lvl=1`（`tap 520 2260` 返回 `ERR_TAP_BOUNDS`，待确认 `tap` 坐标系后补齐自动化冷启动对比）。
- **`AegirPoster` 崩溃修复（`v0023`，`0023-a650-allow-xr10-for-aegirposter.diff`）**：
  - 原先 `+305s` 时 `AegirPoster` 因补丁 `0020` 在 A650 上统一令 `supportsExtendedXR10Formats` 返回 `NO` 而抛出 `CAMetalLayerInvalid: 'unsupported extended range format'`（`CRASH total=16`）。
  - 方案 1：仅在 `getprogname()` 包含 `AegirPoster` 时返回 `YES`，其余进程（WebKit / QuartzCore / SpringBoard）保持 `NO`。在 `macos-vm` 重编并 4 KiB 签名（`CDHash=654f582abb51c59f3cf112e8d0e535bdaa47064a`），基于 `v107.bak` 重包并移除 `firmware/adsp/adsp.mbn`，`bootimg-0.bin` 仍为 `182,546,432 B`（`174.09 MiB`）。
  - 实机复核（`+360.3s`，越过 `+305s` 窗口）：`CRASH total=4`（**0 `AegirPoster` 崩溃**，仅 `launchd`、`MSUEarlyBootTask` 及 `+173s destinationd`、`+195s MTLAssetUpgraderD`），`GPU st=10 pub=1 ok=143 err=0 fsr=0x400 GPU_REC n=0`、`GPU_LF calls=14 hits=14`、`USB rst=1 disc=0 vd=0`、`T=38/34/27°C th=0`。

## 4 项精准收口验收（`bootimg-0.bin` `182,546,432 B` / `174.09 MiB`，`boot_a` 未动）

1. **收口 1：在 `v129` 稳定触摸上无损增量接回 4 类 SLPI 传感器 HID**
   - 保持 `HID_SOURCE/NativeHidInput.cpp`（`v129` 触摸驱动）100% 字节级不动；新增独立 `package/sensors/NativeHidSensors.cpp`（`NativeHidSensor : public IOHIDDevice`，覆盖 Accelerometer / Gyroscope / Orientation / Ambient Light `sensorMode=4` `0x20/0x41`，仅对 Orientation 实例挂 `sensor_edge::installOrientOnly`），恢复 `candidates/bootprogress-hid-event-20261126/EnumaHidStandin.cpp` 并接入 `profiles/enuma/binding_hid.py`（`late_init_sym()` + `profile.json` 依赖）。
   - 实机双门禁 PASS：`TOUCH st=6 rc=0 ev=17→34 hr=17→34 edge=1/1→1/2` + `SWIPE_OK x1=1800 y1=800 x2=600 y2=800` + `DPU_DIRECT flips=164→318 mfail=0 slow=0`；**且** `SENSOR st=11 err=0 rdy=1 frpc=1(2494) qrtr=1(1481→1673→20363) accel=6,-986,-192 gyro=286,286,171 als_mlux=35000 orient=1 hid=30/1/1 frpc_err=0 persist=1`。
2. **收口 2：`COM4 snap` UBWC 4.0 线性截屏（已合入 `v0024` 单帧 UBWC→线性 blit）**
   - 内核侧：`profiles/enuma/binding_display.py` 新增 `gEnumaSnapLinearHold` / `enuma_dpu_set_snap_linear_hold()` / `enuma_dpu_get_linear_flip_seq()` / `enuma_dpu_snapshot_get_linear_pages()`；`package/usb/EnumaUsbCdc.cpp` `handle_snap_cmd()` 在抓屏期间持线性 hold 并读取 `slot->memory` 线性页。
   - GPU 侧：新增 `patches/native-metal/0024-a650-ubwc-snap-linear-mirror.diff`（`CDHash=265fce0e330cc35c15a88f9c4f2c144ccf0dfffa`），在 `presentDrawable` 检测 `Method 9 DPUQ` 返回 `kIOReturnUnsupported` 时通过 `nm_v2_batch_blit_copy_texture` 将当前 UBWC 4.0 帧镜像回线性 anchor `IOSurface`（常态零开销）。
   - 实机验证（`DPU VIG0: addr=0xc2014000` UBWC 4.0 在线、`DPU_DIRECT flips=223 mfail=0 slow=0`、`GPU_REC n=0`）：`snap preview` PNG（`384×614 RGB565`）已 **0 竖条纹**；若抓屏瞬间屏幕处于静止态（未有新帧进入 `presentDrawable`），线性 `slot->memory` 仍保留上一线性帧（如开机苹果 Logo），待后续在 `COM4 snap` 中按需触发 1 帧重绘即可获取实时静止桌面画面。
3. **收口 3：`COM4 tap` 横屏坐标基准、`air-cache.nmpack` 核查与温和触摸提频修正**
   - 确认 `ENUMA_AUTOTEST_DISPLAY_W/H = 2560×1600` 与 `EnumaTouchDriver.cpp:160` 横屏坐标契约一致（`test_autotest` 8/8 PASS ASan+UBSan）；`addons/NativeAdrenoMetal.bundle/air-cache.nmpack`（`853,876 B`）已打包在 `gpuaddon-nativemetal.bin` 内 flat bundle 根目录，匹配 `NativeAdrenoMetalV2.mm:18268` 加载路径。
   - **温和触摸提频修正（参考 `UniXNU-sheng` `HID_GENTLE`）**：`package/power/EnumaCpuFreq.cpp` 将默认 `boost_ms` 调回 `600ms`，并拆分 `full_boost = boot_boost || launch_boost || miss_boost`（100% 睿频）与 `touch_only`（温和响应地板：Silver 75% / Gold 65% / Prime 60%）。实机验证：`tap 400 1420 60` 后 `+150ms` 频率为 **`CPU=1420/1862/2169`**（不再无脑顶死 `1804/2419/3187`），静置回落 `CPU=883/1056/844 L3=825`（`T=35/32/27°C th=0`）。
4. **收口 4：Wi-Fi 活跃传输期抑制离信道后台扫描（5 轮实机对比 100% 收敛）**
   - 在 `package/wifi/EnumaAth11kNet.cpp` `kScanReq` 路径基于 `enuma_wifi_last_io_ns` + `gRxFrames` 增量（`link == ShengWifiLinkUp && !wantSsid && fresh && ioRecent && rxDelta >= 4`）复用既有 `gCachedScan` 延后非必要后台扫描。
   - 实机同口径 5 轮 `ping -n 40 -l 1400`（200 包，对比修复前 `4/7/55`、`4/4/6`、`4/9/116`、`4/4/7`、`4/11/154` ms）：
     | 轮次 | 丢包 | min / avg / max (ms) | `scans` 变化 | `rate` / `txdrop` / `dma fail` |
     | --- | --- | --- | --- | --- |
     | R1 | 0/40 (0%) | `4 / 4 / 7` | `2 → 2`（已抑制） | `1200.9 Mbps / 0 / 0` |
     | R2 | 0/40 (0%) | `4 / 4 / 6` | `2 → 2`（已抑制） | `1200.9 Mbps / 0 / 0` |
     | R3 | 0/40 (0%) | `4 / 4 / 6` | `2 → 2`（已抑制） | `1200.9 Mbps / 0 / 0` |
     | R4 | 0/40 (0%) | `4 / 4 / 6` | `2 → 2`（已抑制） | `1200.9 Mbps / 0 / 0` |
     | R5 | 0/40 (0%) | `4 / 4 / 8` | `2 → 2`（已抑制） | `1200.9 Mbps / 0 / 0` |
- **+483.4s 零回归复核**：`CRASH total=4`（0 `AegirPoster`、0 AMFI）、`BATT unplug=0 plug=0 apsd_rerun=0`（`100% / 4459 mV`）、`USB rst=1 disc=0 vd=0`、`AUDIO st=5 amps=8/8 lpass=5 AUDIO_OTP ok=8/8 fr=1060800 txo=0 perr=0 derr=0`、`UFS hci=0x300 fua=0 s35=2174/0 sense=0x0`、`T=38/33/27°C th=0`。
- 待用户实机确认：
  1. Safari 播放哔哩哔哩（NV12/YCbCr）视频色彩是否恢复正常（无偏红紫/偏绿）；
  2. 锁屏/解锁音效是否完整、音量与节奏是否均匀（15s 功放空闲保持）；
  3. 确认满意后再决定是否授权刷入 `boot_a`。
