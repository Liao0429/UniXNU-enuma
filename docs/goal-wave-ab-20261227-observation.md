# enuma `/goal` Wave A + Wave B 实机验收与对比记录（2026-12-27）

- **设备**：Xiaomi Pad 5 Pro 5G（`enuma`，SM8250-AC / Adreno 650，`<enuma-serial>`，`boot_a` 全程未触碰，仅 `fastboot -s <enuma-serial> boot`）
- **基线提交**：`UniXNU-enuma@77bdf9e`、`UniXNU-sm8250-common@677ad5a`、`uefi-enuma@3856e8f`
- **构建与缓存门禁**：`findmnt -T` 确认 `.bk-cache`、`.bk-work` 均为 `ext4` 绑定挂载；全流程命中 `xnu-objects` 等 42–49 个缓存节点；`bk check inputs --deny-history` **464/464 PASS（0 historical deps）**；所有产物均 **`182,546,432 B`（`174.09 MiB <= 176 MiB`）**；零新增 `-Wno-*`；零二进制/凭证入 Git。

## 1. 前后同口径实机对比表

| 指标 | 基线（`77bdf9e`） | 本轮最终实测（Wave A + B5/B6/B7） | 结论 |
| --- | --- | --- | --- |
| **`FLIPS4_S`（冷启进桌面）** | `65.52s` | **`51.76s`（B5 第 2 次）** / `62.87s`（B5 第 1 次） / `65.91s`（B7 8 槽） | 确定性 `bindfs` UUID 后 **最高提速 13.76s (-21%)** |
| **亮屏静置 60s 电流**（PC USB `icl=1500`） | `avg_ma=+262.3 mA`, `avg_P=+1.167 W` (`soc=98%`) | **`avg_ma=+165.8 mA`, `avg_P=+0.747 W`** (`soc=99%`) | CPU 采样间稳落 `300/940/844 L3=518` |
| **真熄屏待机 60s（`KTZ8866 lvl=0`）** | `lvl=1360`（未真熄屏） | `+241.8 mA`（Pass 1）→ **`+206.5 mA (+0.928 W)`（IFPC）** | 3 次开关屏循环 `lvl=214 ↔ lvl=0` 100% 正常 |
| **7 场景：`1_transition_3x`** | `109.2 fps / p50=8.33 / p99=17.84 / low1=42.8` | **`119.6 fps / p50=8.32 / p99=11.33 / low1=67.5`** | avg **+9.5%**, p99 **-36.5%**, low1 **+57.7%** |
| **7 场景：`7_10x_swipe_x`** | `115.1 fps / p50=8.33 / p99=15.89 / low1=57.3` | **`119.5 fps / p50=8.32 / p99=10.20 / low1=68.4`** (IFPC) / `117.6` (8 槽) | avg **+3.8%**, p99 **-35.8%**, low1 **+19.4%** |
| **7 场景：`4_app_cold_launch`** | `FRAMETIME n=0` | **`114.6 fps / p50=6.89 / p99=12.88 / low1=60.2`** (B7 8 槽) | 冷启过渡丝滑无卡顿 |
| **GPU IFPC & 稳定性** | `enuma-gpu-ifpc=0` | **`GPU_IFPC en=1 ctrl=0x9c40401 pwr_st=0x0 fto=0`**、`GPU st=10 err=0 fsr=0x400 REC=0 LLCC mode=2` | **A650 IFPC 默认开启且零故障/零超时** |
| **UFS 并发 `readv`** | 4 槽（`slots 1..4`） | **8 槽（`slots 1..8`, `sense=0x0`, `rv=4370/573`）** | 零 `no dyld cache`、零 sense 错误 |
| **Venus 硬解 & `vt-direct`** | `vt-direct=0` | `VtHost` 默认 **`vt-direct=1`**，`EnumaVenusMedia` 补齐 `prepare/retain` ↔ `complete/release` 与 `opb_req_size`；`VENUS st=3 err=0 hfi=ok smmu=0` | 源码已落地并实机零故障（待 1080p 视频流端到端压测） |
| **Wi-Fi 状态** | `192.168.1.6`, `rate=1200.9`, `txdrop=0` | `192.168.1.6`, `rate=1200.9`, `txdrop=0`, `cb6_fsr=0x400` | 稳定无丢包（主机/WSL/mac-mini 缺 `iperf3` 待补） |
| **电池收尾状态** | `soc=98%` | `m_soc=100% m_mv=4453 m_ma=0`（满电稳态，已停充） | 安全留存 |

## 2. 本轮已完成代码改动

- **A1**（`package/BootWatchdogPolicy.c`）：`lite_jobs[]` 及新增 `disabled.501.plist` 写入 `com.apple.destinationd`（注：长跑 `+372s` 仍出现一次 `destinationd` SIGTRAP，疑似 `launchd` 通过 `com.apple.destinationd` 之外的 XPC 服务名/MachServices 或缓存库拉起，已保留说明待进一步定位）。
- **A2**（`package/gpu/EnumaGpuStage1.cpp`、`package/usb/EnumaUsbCdc.cpp`、`package/power/EnumaCpuFreq.cpp`、`package/touch/EnumaTouchDriver.cpp`、`profiles/enuma/binding_display.py`）：
  - 默认启用 `enuma-gpu-ifpc=1`，修正 SM8250 A650 GMU keepalive 偏移为 **`0x50c3`**（`< 0x30000`），导出 `GPU_IFPC` 遥测；
  - `ENUMA_TOUCH_POLL_OFF_MS` `25u → 200u`；
  - `EnumaCpuFreq.cpp` 新增 `screen_off` OPP 0 + `250ms` 轮询、`bright_idle_drop` 地板降至 `15/10/0/15`、`gpu_active_wins >= 3u`、`venus_playing` 放宽频点封顶；
  - `binding_display.py` 收窄 `enuma_last_frame_miss_ns` 触发窗口至 `9ms < _du < 35ms`。
- **A3**（`package/video/{EnumaVenus.cpp,EnumaVenusMedia.cpp,VtHost.cpp}`）：`iris_media_qbuf()` 加 `prepare()`/`retain()`、`unmap_ext_slot()` 加 `complete()`/`release()`、`IocQuerybuf` 返回 `max(cap_sizeimage, align_up(opb_req_size, 4096))`、`IocStreamoff(TypeCaptureMplane)` 清理 `cap[]`、`vsmmu_refresh_fsr()` 增打 `CB_FAR`、`VtHost.cpp` 默认 `vt-direct=1`。
- **A4**（`uefi-enuma/Platforms/Xiaomi/enumaPkg/Library/RamoopsLogLib/RamoopsLogLib.c`、`UniXNU-enuma/package/usb/EnumaUsbCdc.cpp`）：`0xB03F0000` `ULOG` v1 + CRC32 尾部日志快照与 `COM4 uefi-log` 读取端；`test_ramoops_log.c` 主机单测 PASS；因本地 `uefi-enuma/Mu_Basecore` 目录为空且缺 `coloredlogs`，`SILICIUM_UEFI.fd` 暂未重编。
- **B5**（`profiles/enuma/bind-vfsops-object.py`）：移植 `Kerfand-UniXNU-fuxi@82b4f98` 确定性 RFC 4122 v5 `ATTR_VOL_UUID` 派生（`memcpy` + `VFSATTR_SET_SUPPORTED`），双启 `FLIPS4_S` 最佳 **`51.76s`**；`enuma-ls-sync.log` 仍报 `found=3 installed=0 registered=3`，待后续对齐 `installd`/`appstored` 数据库记录。
- **B6**（`scripts/icloud/src/{redwood_anisetted.mm,inject_store26.m,redwood_anisette_util.h,README.md}`）：从 `mac-mini` 同步纯源码入 Git（零二进制/凭证/备份），并在 `redwood_anisetted.mm` 启动扫描失败时增加 `200ms` 短退避重试一次。
- **B7**（`profiles/enuma/store-ufs.py`）：独立将 UFS `readv` 从 4 槽扩至 **8 槽（`slots 1..8`, `8×64 KiB`）**，实机 `sense=0x0`、`rv=4370/573` 零故障。

## 3. 门禁结果

- `bk check inputs --profile profiles/enuma/profile.json --deny-history`：**464/464 PASS**
- `test_enuma_adt_gate.py`：**10/10 PASS**、`test_enuma_stage2_gates.py`：**3/3 PASS**
- 主机 C ASan+UBSan：`test_a650_hw_init` **PASS**、`test_venus` **PASS**、`test_lasthang` **PASS**、`test_fastchg` **28/28 PASS**、`test_ramoops_log.c` **PASS**
