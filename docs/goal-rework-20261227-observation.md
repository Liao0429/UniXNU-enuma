# enuma 返工补漏 + `COM4 reboot` + 定时自动锁屏实机验收报告（2026-12-27）

> 设备：`enuma`（Xiaomi Pad 5 Pro 5G / SM8250-AC / `<enuma-serial>`）｜系统：iPadOS 17.7.11（`21H461` / XNU 10063）
> 全程仅使用 `fastboot -s <enuma-serial> boot`（未刷写 `boot_a` 或任何 UFS 分区）；所有构建均在 `ext4` 绑定挂载 `.bk-cache`/`.bk-work` 上执行并命中基础大节点缓存。

## 一、7 项必做清单验收总表

| # | 项目 | 状态 | 关键实测证据与结论 |
| --- | --- | --- | --- |
| 1 | **`vt-direct=1` 真实 1080p 硬解实播压测** | ✅ 已闭环 | 局域网 `mac-mini:18080` 托管 `90s 1080p 30fps H.264`（`test_1080p.mp4`），内置 Safari 真实硬解播放：`VTPV stage=2 opens=2 msgs=1086 sent=1228 drop=0 sess=2 in=428 out=286 dir=2 cp=0`（`vt_host_direct` 按会话计数，**2/2 会话全走零拷贝、`cp=0`**）、`VENUS st=3 err=0 fw=1974900 irq=1654 hfi=ok smmu=0 ctrl=0x40000001 pll=0xd8000007 rcg=0x100101`、`VMEDIA seq=4 ebd=396 fbd0=0 fbd1=396(nz=393) err=0x0`（彻底零 `FSR=0x80000402`）；`stage 30 failed: 803` 发生在自动锁屏熄屏挂起 Safari 瞬间（2000ms wait timeout）。 |
| 2 | **彻底根治 `destinationd` 崩溃循环** | ✅ 已闭环 | 对照 `nx789j` 查明真实 launchd label 为 **`com.apple.maps.destinationd`**（而非 `com.apple.destinationd`）；在 `package/BootWatchdogPolicy.c` `lite_jobs[]` 与 `disabled.501.plist` 加入 `com.apple.maps.destinationd` 后，实机运行 **`626.6s`（> 10 分钟）**，`destinationd` 崩溃数 = **`0`**（此前 `+372s` 必崩）。 |
| 3 | **App Store 云图标 / `LaunchServices` `installed=0`** | ⚠ 容器注册已修，`.csstore` 跨启持久化受 `21H461` 架构限制暂留 | ① 实机 `klog` 捕获 `container=0` 真因：`System Policy: enuma-ls-sync(68) deny(1) file-read-data /private/var/mobile/Containers/Data/Application`。参考 `Kerfand` `FuxiUicache.m` 改用 `MobileContainerManager` (`MCMAppDataContainer`) 并补齐 `BundleContainer`/`EnvironmentVariables`/`IsContainerized`/`LSInstallType`/`CompatibilityState`/`no-sandbox`/`AppDataContainers` 权限后，**`dataContainers dirs=185 meta_ok=185 meta_fail=0 map=185`**、3 个 App 全部 **`container=1 post_reg installed=1`**。<br>② `profiles/enuma/bind-vfsops-object.py` 已补齐 `validattr.volattr`/`nativeattr.volattr` 的 `ATTR_VOL_UUID`（核实已编入 `bind_vfsops.c:613,619`）。<br>③ 查明 `package/EnumaFirstBootPrefs.c:741` `enuma_drop_ls_csstores_every_boot()` 默认 `ls_opt=1`；改为 `ls_opt=0` 后连续两次冷启 `enuma-ls-sync.log` 稳定输出 **`found=3 installed=3 registered=0 pending=0`**，但 `SpringBoard` 每次启动抛 `NSInvalidArgumentException: -[__NSSetM removeObject:]: object cannot be nil` 陷入崩溃循环（`CRASH total=30`, `flips=4`）。经 **`Gemini Neon (High)`** 深度核查确认：`Kerfand-UniXNU-fuxi` 自身在 `82b4f98` 后 3 分钟（`23071ff`）亦因同样 `MNT_DONTBROWSE` `bindfs` 卷被 `lsd` 判 offline 回退每启删除 `.csstore`，`j716f` 亦然；无零副作用最小补丁。故保持安全默认 `ls_opt=1` 并保留 `MCMAppDataContainer` 修复，完整路线图已写入 `ISSUES.md` #7。 |
| 4 | **剩余 XNU 10063 性能优化与开机压缩** | ✅ 已闭环 | ① **独立二分 `vm_compressor=2`**：未复现 `no dyld cache`（`CRASH total=2`），但冷启从基线 `COM4 ~39s / FLIPS4 ~52–79s` 暴退至 **`124.76s / 171.64s`**（约 **3× 更慢**），**已回退**。<br>② `fuxi-dyld-pager-source-release.patch`：源码核实 XNU 10063 `vm_dyld_pager.c` 无 `dyld_pager_peek`/`mwli_page_size`（仅适用于 `xnu-12377` iOS 27），不适用。<br>③ `t970-mgcache-once`：本地无补丁源码；`edge-ep-bg-keep`/`edge-gold-spill-e` 依赖 `fuxi` 专属 `sheng_sched_has_active_gpu_render`。<br>④ `NativeMetal`：已核实 `wh1stl3/NativeMetal` 内置只读 `air-cache.nmpack`（`NMAIRPK1`，462 条目 `v12/v6`），无需叠加 4 线程异步编译池。 |
| 5 | **Wi-Fi 吞吐局域网实测（无 `iperf3`）** | ⚠ 已完成多轮实测定位瓶颈 | 在 `mac-mini` (`192.168.1.13:18081`) 部署 Python TCP 测速服务端，机内实测（`enuma` 实际运行 `EnumaAth11kStack.cpp` `COH_WB` 模式，`tx_ring_size=2048`, `rate=1200.9 Mbps`, `txdrop=0`, `cb6_fsr=0x400`, `enuma-wifi-cached` 仅在非一致性路径生效）：<br>· 单流（默认缓冲，5 轮）：轮次 1 `AVG DL=300.5 Mbps (peak 396.1)` / `AVG UL=145.4 Mbps (peak 440.5, 衰减至 23.2)`；轮次 2 `AVG DL=309.1 Mbps (peak 411.6)` / `AVG UL=319.4 Mbps (peak 425.2)`。<br>· 4 并发流（`2 MiB` Socket 缓冲，`4×32 MiB = 128 MiB`/轮，5 轮）：`AVG P4_DL=348.8 Mbps`（`323.8..386.2` 稳态）/ `AVG P4_UL=86.1 Mbps`（`81.5..96.0`），`live_dma=10555 peak_dma=10555 pool_kb=4511`。零断流、零丢包，受限于 `ath11k` `COH_WB` 缓冲池与并发 TX 竞争，待专项跟进（已记入 `ISSUES.md` #14）。 |
| 6 | **修复 `COM4 reboot` 回到 `fastboot`** | ✅ 已闭环 | 根因：`uefi-enuma` `RamLogReset()` 开机即置 PM8150 `PON_SOFT_RB_SPARE (0x8F)` 为 `PON_REASON_BOOTLOADER (0x04)`，`EnumaUsbCdc.cpp` `trigger_psci_reboot(false)` 未清除 `PON_SOFT_RB_SPARE` 与 `IMEM_RESTART_REASON (0x146BF65C)`。已抽出 `clear_reboot_bootloader_flags()` 在 `COM4 reboot` 与 `trigger_psci_reboot(false)` 显式清零并串口回显 `pon_ok/pon/imem_ok/imem`；实机执行 `COM4 reboot` 后已正常脱离 `fastboot` 冷重启（`fastboot devices` 不再回落）。硬件边界：`boot_a` 仍为原厂/Android，冷重启后由 ABL 引导 `boot_a`。 |
| 7 | **修复定时自动锁屏/熄屏未生效** | ✅ 已闭环 | 在 `scripts/icloud/enuma-ls-sync.m` 增加带 `.enuma-autolock-migrated-v1` marker 的 `migrateAutoLockPrefsIfNeeded()`；实机日志确认移除 `SBDisableAutoDim (was=1)`、`SBDontDimOrLockOnAC (was=1)`、`SBDisableIdleSleep (was=1)` 并原子回写 `com.apple.springboard.plist`；二次冷启打印 `autolock: already migrated (marker present)`；实机静置自动先变暗再熄屏至 **`KTZ8866 lvl=0 goal=0`**（`BL_HIST n=4`），发送 `COM4 key power 150` 后 **100% 正常亮屏唤醒至 `lvl=214`**（`BL_WAKE n=1`、`DPU_DIRECT flips=1103 mfail=0`）。 |

## 二、关键同口径对比表

### 冷启时间对比（`vm_compressor=2` 独立二分 vs 最终干净镜像）

| 配置 | `COM4_OK` | `FLIPS4_OK` | `CRASH` | 结论 |
| --- | ---: | ---: | ---: | --- |
| `vm_compressor=2`（8 槽 UFS `readv`） | `124.76s` | `171.64s` | `2`（无 `no dyld cache`） | 慢 ~3×，**回退** |
| **最终干净镜像**（`ls_opt=1`, 无 `vm_compressor=2`） | **`39.12s`** | **`79.93s`** | **`2`**（零运行时崩溃） | **保留** |

### Wi-Fi 局域网吞吐实测（`mac-mini:18081`，`COH_WB`，`rate=1200.9 Mbps`，`txdrop=0`，`cb6_fsr=0x400`）

| 测试口径 | 下载均值 / 峰值 | 上传均值 / 峰值 | `live_dma` / `pool_kb` |
| --- | ---: | ---: | ---: |
| 单流默认缓冲（轮次 1，5 轮） | `300.5 / 396.1 Mbps` | `145.4 / 440.5 Mbps` | `9898 / 3271 KB` |
| 单流默认缓冲（轮次 2，5 轮） | `309.1 / 411.6 Mbps` | `319.4 / 425.2 Mbps` | `7706 / 37 KB`（测前） |
| 4 并发流 `2 MiB` 缓冲（`128 MiB`/轮，5 轮） | `348.8 / 386.2 Mbps` | `86.1 / 96.0 Mbps` | `10555 / 4511 KB` |

## 三、门禁与最终干净镜像验证

- 彻底清除 `scripts/icloud/enuma-ls-sync.m` 中所有临时测速/Safari 拉起代码并停掉 `mac-mini` 临时 `18080/18081` 服务；干净重编 4K 签名并重建 overlay（`gpuaddon-nativemetal.bin` `32,251,056 B`, 56 entries; `owner-trust-nativemetal.bundle` `62,608 B`, 3 modules, `33/33 Mach-O`）。
- 镜像体积：`out/current/bootimg-0.bin` = **`182,546,432 B`（`174.09 MiB <= 176 MiB`）**。
- 门禁：`bk check inputs --deny-history` **464/464 PASS**；`test_enuma_adt_gate.py` **10/10 OK**；`test_enuma_stage2_gates.py` **3/3 PASS**；主机 C ASan+UBSan `test_a650_hw_init` / `test_venus` / `test_lasthang` 全通。
- 最终干净镜像实机复核：`GPU_LLCC mode=2`、`GPU_IFPC en=1 ctrl=0x9c40401 fto=0`、`VENUS st=3 smmu=0 err=0 pll=0xd8000007 rcg=0x100101`、`CRASH total=2`、`enuma-ls-sync` 3/3 `container=1 post_reg installed=1`、`SCENE 4_app_cold_launch 109.1 fps`、`BATT m_soc=100 m_mv=4453 m_ma=0`。
