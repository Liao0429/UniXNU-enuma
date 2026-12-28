# enuma LaunchServices 全闭环、残留侧载清理与外放音频精修验收报告（2026-12-28）

> **状态**：`self-checked`（仅 `fastboot boot`，未刷写 `boot_a`；零序列号 / MAC / BSSID / SSID / Apple ID）  
> **最终镜像**：`out/current/bootimg-0.bin` — `182,546,432 B`（`174.09 MiB <= 176 MiB`），SHA-256 `C937E489291DA0168F4CCBC01A6416E8FBEC8502B033BFAFBE8EE69E429FBBEC`（用户复核后回退默认 `ls_opt=1`；此前 `ls_opt=0` 镜像为 `6986D73F...`）

---

## 更新补充（2026-12-28 09:07 用户实机复核）
- 用户反馈桌面系统 App 仅剩 Safari / 短信 / 设置 / 相册 / App Store。
- 实机 `COM4` 核查确认 `/Applications` 下全部 29 个 staged 系统 App 包体完整、`sa=5/0/0/0`、`CRASH total=2`。
- 根因：虽然 Phase 2A 已消除 `SpringBoard` 崩溃循环，但 **`ls_opt=0` 重载持久化 `.csstore` 时 `lsd` 仍将 `/Applications` `bindfs` 叠挂判为 offline**，裁掉全部 29 个 staged 系统 App。
- 处置：已将 `package/EnumaFirstBootPrefs.c` 默认 `ls_opt` 恢复为 `1`（保留 `ls-store=0` 调试开关），完整保留 Stage 1、Phase 2A、侧载清理、`EnumaAudioGuard.h` 与 `EnumaAudioSpin.h`，重编镜像 `C937E489...` 并重新 `fastboot boot`；`#7` Stage 2 已记回 `enuma/ISSUES.md`。

## 更新补充（2026-12-28 10:22 B 站 HD 2s 卡顿闪绿帧回归修复）
- 用户反馈播放 B 站 HD 视频再次出现播 2s 后卡顿闪绿帧。
- `Gemini Neon (High)` 对比 `adeb70e..HEAD`（`adeb70e` 为 60s 1080p 零绿帧基线）锁定 `e839af1` 引入的回归：
  1. `EnumaVenusMedia.cpp` 去掉 `!decode_order` 对 `>=1080p` 强制下发 `WORK_MODE=2`，与 `OUTPUT_ORDER_DECODE` 冲突；
  2. `start_hfi_session_locked()` / `iris_media_close()` 在持锁活跃期热切 `VIDEO_PLL0`（`enuma_venus_set_opp(3u/0u)` 缺 `PLL_OUTCTRL`/latch 握手）并向解码器下发编码器专属 `HFI_PROPERTY_CONFIG_FRAME_RATE (0x2001)`；
  3. `enuma_venus_wake_rx()` 位于 `SESSION_INIT_DONE` 等待之后，且 `enuma_venus_read_msg()` 重装 `rx_req=1` 后缺一次重查；
  4. `VtHost.cpp` `CaptureInFlight` 20→16、`AsyncInFlight` 3→6、`OutputBuffers` 4→8。
- 修复：`EnumaVenusMedia.cpp` 恢复 `(!decode_order && ...)` `work_mode=1`、移除热切 `set_opp` 与 `0x2001`、前置 `enuma_venus_wake_rx()` 并改空闲兜底 `50ms`；`EnumaVenus.cpp` `enuma_venus_set_opp()` 默认 `max_opp=0` 且就绪后拒绝热切、`rx_req=1` 后补重查；`VtHost.cpp` 恢复 `OutputBuffers=4 / CaptureInFlight=20 (4K=8) / MaxSyncReplies=8 / AsyncInFlight=3`。
- 验证：`test_venus`（gcc ASan+UBSan+`-Werror`）PASS、`bk check inputs --deny-history` `473/473 PASS`、新镜像 `182,546,432 B`（`174.09 MiB <= 176 MiB`，SHA-256 `8E640FF01A0761A50AB54313C3FAB49226382AA94B9792081F5CF7CCEFBDE1E0`）；实机 `fastboot boot` 启动 `CRASH=2`、`AUDIO 8/8 HALO`、`GPU_REC=0 fsr=0x400 DPU mfail=0`、`BATT 100% 0 mA 24°C`。待人工实播 B 站 HD 1080p 复核。

---

## 一、已完成内容与实机验证

### 1. 残留侧载 App（`IPAInstaller` / `AppSyncTest`）彻底清理
- **代码与 overlay**：
  - `scripts/appsync/AppSync.m` 移除 `/Applications/IPAInstaller.app` 特判，补 `..` 路径穿越保护，保留 App Store / FairPlay 必需的 `UniXNUAppSync.dylib` 与 `libunixnu-ldid.dylib`；
  - `profiles/enuma/vfs-attrlist-object.py` 清理过期注释；
  - `scripts/test_enuma_icloud_stage1.py` 增加 `AppSyncTest` 防回归断言与内核 `DYLD_INSERT_LIBRARIES` 断言。
- **持久 UFS 一次性迁移清理**：
  - `package/EnumaFirstBootPrefs.c` 新增栈安全 `enuma_rm_tree_bounded()`、`enuma_is_legacy_sideload_bid_in_plist()` 与 `enuma_purge_legacy_sideload_apps()`（严格白名单 `IPAInstaller.app` / `EnumaAppSyncTest.app` / `AppSyncTest.app` 及 `org.unixnu.enuma.{ipainstaller,appsynctest}`，绝不误伤音频 HAL `org.unixnu.enuma.audio.driver`），marker `/private/var/mobile/Library/SpringBoard/.enuma-purge-sideload-v1`，命中清理时强制执行一次 `.csstore` 重建。
- **实机核验**：`/Applications` 与 `/private/var/containers/Bundle/Application/` 仅含 3 个真实 App Store 应用，零 `IPAInstaller` / `AppSyncTest`。

### 2. `#7` LaunchServices Stage 1 & Stage 2 全闭环（`.csstore` 跨启持久化）
- **Stage 1 重编与 4K 签名（`mac-mini`）**：
  - `scripts/icloud/enuma-ls-sync.m` 移除未用 `kDataRoot` / `buildDataContainerMap()`，使用 `-Wall -Wextra -Werror` 与仓内 `enuma-ls-sync-entitlements.plist` 编译 4K 签名（`73,520 B`）；
  - `scripts/appsync/AppSync.m` 移植类方法 hook `+[MICodeSigningVerifier _validateSignatureAndCopyInfoForURL:withOptions:error:]`、内存 `application-identifier` 补注与重入锁保护，编译 4K 签名（`80,080 B`）；
  - `assemble_rootfs_overlay.py` 声明式总装：`gpuaddon-nativemetal.bin` `29,336,664 B`（49 entries）、`owner-trust-nativemetal.bundle` `62,512 B`（`macho=29/29 sig=1/1 extra=17/17 OK`）。
- **Stage 2 Phase 2A（内核 `DYLD_INSERT_LIBRARIES` 替代 App 根 `bindfs`）**：
  - `profiles/enuma/arkv-objects.py` 为 `/Preferences.app/Preferences`、`/AppStore.app/AppStore` 注入 `libredwood_store.dylib`，为 `/System/Library/CoreServices/SpringBoard.app/SpringBoard` 注入 `UniXNUAppSync.dylib`，移除 `icloud-apps` 与 `appsync-coreservices` 两处 `bindfs`（减重 ~1.3 MiB）；
  - 新增叶节点 `profiles/enuma/mac-base-object.py`（补 `SpringBoard` 与 `Preferences` 至 AMFI call 90 白名单，不改 `patches/xnu/*`）；
  - 清理 `profiles/enuma/package.py` 死常量 `LS_CONTAINER_WAIT_TEXT_FIXUP`。
- **Stage 2 Phase 2B（`/Applications` 去 `MNT_DONTBROWSE` + `native_reported_fsid()`）**：
  - `profiles/enuma/bind-vfsops-object.py` 仅对启动 `/Applications` `bindfs` 省略 `MNT_DONTBROWSE`；
  - 新增叶节点 `profiles/enuma/vfs-syscalls-object.py`（含 `coreservicesd` 真实 `f_fsid` 例外防 `FileIDTree` SIGABRT）与 `profiles/enuma/bind-vnops-object.py`，更新 `profiles/enuma/vfs-attrlist-object.py`（5 处 `ATTR_PACK8` 左值绑定）；
  - `package/EnumaFirstBootPrefs.c` 切换默认 `ls_opt = 0`（保留 `ls-store=1` 回退 boot-arg）。
- **实机双冷启验收**：
  - **Boot 1（`ls-store=0`）**：`CRASH total=2`（`+61s` 进系统，较此前 `+72s` 快 `11s`），零 `SpringBoard` / `coreservicesd` 崩溃，`enuma-ls-sync.log` 实测 `pass 1/6: scanning /private/var/containers/Bundle/Application (direct MCM lookup)`、`found=3 installed=3 registered=0 pending=0`。
  - **Boot 2（`ls-store=0`）**：`CRASH total=2`（`+62s`），`found=3 installed=3 registered=0 pending=0`，零回归。

### 3. `#4` 外放部分频率破音修复（Q30/Q12 冲程保护 + DRC + `-6 dBFS` 软限幅）
- **根因**：`EnumaAudioDriver.cpp` 原 Q14 DF-II-T 低音 `200 Hz HPF` 截断畸变与极限环直流偏置（脉冲后锁死在 `-1316 LSB`）；主音频路径缺 `-6 dBFS` 软限幅保护；`Cs35l41Amp.c` / `Cs35l41Halo.c` 注释误标 `8.5 dB`（实为 `5.5 dB`，`code n = n + 0.5 dB`；OEM `mixer_paths_overlay_static.xml` 为 `18.5 dB`）。**严禁盲降低档音量**：`EnumaAudioVolume.h` 与寄存器值保持不变。
- **改动**：
  - 新增纯 C11 无浮点 `package/audio/EnumaAudioGuard.h`：Q30/Q12 `120/200/0 Hz` HPF（默认 `120 Hz`，`enuma-audio-hpf` 可切）、音量感知立体声联动 2:1 DRC（`vol < -6 dB` 或峰值 `< -9 dBFS` 时锁定 `65536` 零衰减）、立体声联动 `-6 dBFS (16384)` 软限幅、Q30/Q12 分频（低音 `2.8 kHz` 1 阶 LPF、高音 `2.4 kHz` 2 阶 Butterworth HPF + `-3 dB`）；
  - `EnumaAudioDriver.cpp` 默认 `m_speakerFxMode = 0u`（避开 8/8 Halo DSP 前双重 EQ，保留 `enuma-speaker-fx=1|2|3`），在 `setIoActive(true)` / 下电 / mute 复位滤波器状态；
  - `Cs35l41Amp.c` 与 `Cs35l41Halo.c` 仅修正 `8.5 dB -> 5.5 dB` 注释；
  - 主机 C 单测 `test_audio.c` 经 UBSan 发现并修复 `EnumaAudioGuard.h` 两处负值左移/右移（改为乘法与带符号整除）。
- **状态**：工程与单测（18/18 ASan+UBSan+`-Werror`）全通；**待用户实耳复核各频段破音消除效果**。

### 4. `#17` 横屏立体声声道自动旋转（`audio_spin`）
- 新增纯 C11 无浮点 `package/audio/EnumaAudioSpin.h`：8-slot TDM 4 向 `right_mask`（`1=0x95, 2=0x6A, 3=0x0F, 4=0xF0`），平放 `0/5/6` latch，`enuma-audio-spin=0|1|2` 开关，480 帧（10 ms）无咔嗒整数线性交叉淡化。
- `package/sensors/EnumaSlpiProbe.cpp` 导出原子 `enuma_slpi_audio_orient`（bit[3:0] 主方向、bit[4] 覆写位）；`EnumaAudioDriver.cpp` 每个 period 原子读取并导出 `enuma_audio_get_spin_diag()`；`EnumaUsbCdc.cpp` 在 `COM4 audio` 输出 `AUDIO_SPIN`。
- **实机遥测验证**：
  - `COM4 orient 1` → `AUDIO_SPIN mode=1 ovr=1 orient=1 rmask=0x95 sw=2 xfade=2 map=BRH:R,BLH:L,BRL:R,BLL:L,TRH:R,TLH:L,TLL:L,TRL:R`
  - `COM4 orient 3` → `AUDIO_SPIN mode=1 ovr=1 orient=3 rmask=0x0f sw=3 xfade=3 map=BRH:R,BLH:R,BRL:R,BLL:R,TRH:L,TLH:L,TLL:L,TRL:L`
  - `COM4 orient 4` → `AUDIO_SPIN mode=1 ovr=1 orient=4 rmask=0xf0 sw=4 xfade=4 map=BRH:L,BLH:L,BRL:L,BLL:L,TRH:R,TLH:R,TLL:R,TRL:R`
  - `COM4 orient auto` → `AUDIO_SPIN mode=1 ovr=0 orient=4 rmask=0xf0 sw=4 xfade=4 map=BRH:L,BLH:L,BRL:L,BLL:L,TRH:R,TLH:R,TLL:R,TRL:R`
- **状态**：遥测与单测全通；**待用户实耳复核横竖屏左右声道方位听感**。

---

## 二、门禁与最终整机健康检查
- `bk check inputs --deny-history`：`473 unique files, 0 failures, 0 historical dependencies` (`PASS`)
- `scripts/test_enuma_icloud_stage1.py`：`2/2 OK`
- `scripts/tests/test_enuma_stage2_gates.py`：`3/3 PASS`
- `package/audio/test_audio.c`（`clang -std=c11 -O1 -g -Wall -Wextra -Werror -fsanitize=address,undefined`）：`18/18 PASS`
- 最终干净镜像实机：`CRASH total=2`（0 运行时崩溃）、`AUDIO st=5 amps=8/8 amp_rc=0 lpass=5 lpass_rc=0 HALO=8/8 fail=0x0 rc=0`、`GPU_REC=0`、`fsr=0x400`、`GPU_LLCC mode=2`、`GPU_IFPC en=1 fto=0`、`DPU_DIRECT flips=126 mfail=0 slow=0 maxus=8837`、`UFS sense=0x0`、`BATT_FG m_soc=100 m_mv=4447 m_ma=-29 m_t=27`。
