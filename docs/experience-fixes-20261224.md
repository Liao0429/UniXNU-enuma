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
- 待用户实机确认：
  1. Safari 播放哔哩哔哩（NV12/YCbCr）视频色彩是否恢复正常（无偏红紫/偏绿）；
  2. 锁屏/解锁音效是否完整、音量与节奏是否均匀（15s 功放空闲保持）；
  3. 确认满意后再决定是否授权刷入 `boot_a`。
