# enuma 收口专项实机验收报告（2026-12-27）

> 范围：`ISSUES.md` **#3（系统级联网原厂 App）**、**#5（`COM4 orient` 横屏 6 场景视觉遗留）**、**#14（Wi-Fi `COH_WB` O(1) Slab 优化）**。  
> 设备：Xiaomi Pad 5 Pro 5G（SM8250-AC / iPadOS 17.7.11 `21H461`，`<enuma-serial>`，全程仅 `fastboot boot`，未刷写 `boot_a`）。  
> 隐私声明：本报告已全面脱敏，不含任何真实账户、定位地名、设备序列号、MAC、BSSID、SSID 或外网 IP。

## 一、核心构建产物

| 项目 | 数值 / 哈希 |
| --- | --- |
| 最终镜像 `out/current/bootimg-0.bin` | `182,546,432 B`（**`174.09 MiB <= 176 MiB`**） |
| Wave 4 SHA-256 | `EB1C9DF1FD97AB754A11709FD38D5008323FED71F007C683147EF2709C40103A` |
| `gpuaddon-nativemetal.bin` | `32,258,048 B`（56 entries） |
| `owner-trust-nativemetal.bundle` | `62,608 B`（3 modules, `macho=33/33 sig=1/1 extra=17/17 OK`） |
| `wh1stl3/NativeMetal` (`feat/enuma-a650`) | `c86f8ca`（`CDHash=95faca43088dbaa1ba92b5e631b4630d0365d728`） |

## 二、#3 系统级联网原厂 App 闭环实测

### 根因与修复
1. **`profiles/enuma/arkv-objects.py`（核心根因）**：`merge-filelist.py` 用 `arkv-objects.py` 生成的 `candidate/kern_exec.o` 覆盖了 `xnu-objects.py` 的 `kern_exec.o`，导致 `enuma-appleid-compat-inject.patch` 的 `kern_exec.c` 两段注入逻辑在最终内核中 100% 丢失。已将两段注入同步接入 `arkv-objects.py`（二进制断言 5/5 命中 `enuma-appleid-inject`、`/Weather.app/Weather`、`/Music.app/Music`、`/com.apple.weatherkit.authservice`）。
2. **`patches/xnu/enuma-amfi-dyld-inject.patch`**：补齐 `passd`、`amsengagementd`、`jetpackassetd`、`bookassetd`、`bookdatastored`、`storebookkeeper`、`tipsd`、`translationd`、`com.apple.weath`。
3. **`patches/xnu/enuma-sandbox-anisette-ro.patch`**：
   - 将 `/private/var/hakios_sapd/{anisette_url,storefront}.txt` 只读放行移至 `mac_vfs.c` `MAC_CHECK(vnode_check_open, ...)` 之前，实机 `akd` 沙盒拒绝刷屏归零（`akd_anisette_deny=0`）；
   - 在 `mac_socket.c` `MAC_CHECK(socket_check_connect, ...)` 之前放行平台二进制连接本地回环 `127.0.0.1:6969`。
4. **`scripts/icloud/src/inject_store26.m`**：
   - `rw_sync_http_request()` 新增通用 raw POSIX socket `rw_loopback_http_request()`，绕过沙盒 UI App ATS `-1022`；
   - 补齐同步 `+[AMSMescal signatureFromData:type:bag:error:]`、`rw_sapd_sign` 限频日志、`rw_anisette_configured_url` 30 秒 TTL 缓存；
   - 修复 `passd` CoreData `NSXPCStore` 重定向键名（优先 `@"serviceName"` + `@"agentOrDaemon"` 并清除 `readOnly`），实机 `passd` FinanceKit SIGTRAP **归零（0 次崩溃）**；
   - 为 `Music`/`itunescloudd` 新增 `ICEnvironmentMonitor` hook，消除「你已离线」提示；
   - 为 `Weather`/`WeatherWidget`/`WeatherPoster` 新增 `CAMetalLayer.setPixelFormat:` 保护（`550..555` → `80` `BGRA8Unorm`），消除 `CAMetalLayerInvalid: unsupported extended range format` 闪退。

### 逐项实测表

| App | 实测状态 | 截屏结论 | 崩溃数 |
| --- | --- | --- | --- |
| **天气 Weather** | ✅ 完全在线 | 实时温度、最高/最低、逐小时、10 天预报、紫外线、日落、降水及动态背景完整渲染（`<redacted-location>`） | 0 |
| **Apple Music** | ✅ 完全在线 | 「你已离线」彻底消除，正常加载优惠推荐卡片与账号头像状态 | 0 |
| **Apple 播客 Podcasts** | ✅ 完全在线 | 真实播客封面海报与《探索更多内容》推荐卡片正常在线加载 | 0 |
| **App Store** | ✅ 完全在线 | 推荐位、榜单与图标完整在线加载 | 0 |
| **地图 Maps** | ✅ 完全在线 | 矢量地图在线加载渲染正常 | 0 |
| **图书 Books** | 正常启动 | 进入主页阅读目标界面（本地库正常） | 0 |
| **Apple TV** | 正常启动 | 正常进入界面（本地无同步视频） | 0 |
| **Safari** | 正常启动 | 正常打开 | 0 |
| **股市 Stocks** | 正常启动 | 正常进入欢迎页 | 0 |
| **翻译 Translate** | 正常启动 | 正常进入欢迎页 | 0 |

## 三、#5 横屏 3 处视觉遗留闭环实测

1. **`COM4 orient <1..4|auto>`**（`EnumaSlpiProbe.cpp` + `EnumaUsbCdc.cpp`）：新增软件方向锁定与 `auto` 恢复真实 SLPI 方向，实机 `ORIENT_OK o=3 rc=0` / `ORIENT_OK o=auto rc=0`，全程 `GPU_REC=0, fsr=0x400`。
2. **① 背景 90° 压缩旋转**：控制中心模糊背景正立清晰，无 90° 压缩旋转。
3. **② 横屏桌面左下/右下黑角 & 锁屏四角大圆弧黑角**：定位根因为 `main.caml` 中 4:3 圆盘壁纸 `J120.png` 在 16:10 横屏下覆盖半径不足；调整横屏 Lock `transform.scale.xy` (`1 -> 1.16`) 与横屏 Home (`1.12 -> 1.22`) 后，实机横屏桌面与横屏锁屏四角 **100% 饱满通透，黑角彻底消失**。
4. **③ Spotlight 搜索框圆角毛边**：定位根因为 Adreno 650 single-sample 模式下仍对外宣称支持 2x/4x MSAA；在 `wh1stl3/NativeMetal` (`c86f8ca`) 对齐 `supportsTextureSampleCount:` 与 `alphaToCoverage` 后，实机 Spotlight 搜索面板圆角平滑锐利无毛边。

## 四、#14 Wi-Fi `COH_WB` 40 MiB O(1) Slab 优化

- 在 `package/wifi/EnumaAth11kStack.cpp` 中，从同一块 64 MiB `COH_WB` 映射划出后 `40 MiB` 作为 `gStream` O(1) free-list slab（前 `24 MiB` 保留给固定 ring），不额外创建第二个 `IOMemoryMap`，并跳过 `gArena.cached == true` 下的 `cacheLines()` 维护。
- 实机收发 `36,895+` 包稳态指标：`dma=COH_WB slab=7750/7750(f=0) csum=1 pool_hit=58493 pool_miss=7750 pool_kb=136(77) live_dma=7750 fail=0 txdrop=0 cb6_fsr=0x400 chip_t=33C wrk=8/91us/y0`。
- 注：`mac-mini:18081` 5 轮 TCP 并发上传（对比基线 `P4_UL 86.1 Mbps`）吞吐复测待后续独立补测。

## 五、门禁与保电

- `bk check inputs --deny-history`：**465/465 PASS**（0 failures, 0 historical dependencies）
- `test_enuma_adt_gate.py`：**10/10 OK**
- `assemble_rootfs_overlay.py`：**`macho=33/33 sig=1/1 extra=17/17 OK`**
- 最终电池状态：**`BATT_FG m_ok=1 m_mv=4473 m_ma=+274 m_soc=99 m_t=29`**（稳定正充电，留系统在线）。

## 六、收尾回归修复：Dock/控制中心圆角消失 + 开关控制中心桌面闪黑

- **现象**：用户反馈底部程序坞（Dock）圆角消失、控制中心全部模块圆角消失、锁屏通知卡片变直角矩形，且下拉/收回控制中心时整个桌面与壁纸变纯黑（仅右上角状态栏可见）。
- **二分排除过程**（全程保持 `boot_a` 不动，10 fps 连拍逐帧审看）：
  1. 完整还原 `NativeAdrenoMetalV2.mm` 至 `37d0541`（`CDHash=1e83c1e6...`，排除 `c86f8ca`）→ 3 项回归仍 100% 复现；
  2. 换入 `19c2d91`（Dec 26 18:46）→ 仍 100% 复现；
  3. 直接启动 `out/boot-wave3-refactored.img`（Dec 26 04:38 基线镜像）→ **✅ 完美圆角 + 零闪黑**；
  4. 将 `boot-wave3-refactored.img` 内的预 PR #385 `NativeAdrenoMetal.bundle` 配当前 `991fa74` 内核 → 仍 100% 复现（彻底排除整个 `NativeMetal` 与 `Mesa ir3 PR #385`）；
  5. 关闭 `enuma-llcc=0 enuma-gpu-ifpc=0`（实测 `GPU_LLCC mode=0, GPU_IFPC en=0`）→ 仍 100% 复现（排除 LLCC 与 IFPC）。
- **确凿根因**：逐项比对 `NGPUADD2` overlay 与 `boot-wave3-refactored.img` 的差异，定位 `.cache/overlays/system/xpc/launchd.plist` 中 `com.apple.backboardd.plist` 与 `com.apple.SpringBoard.plist` 被残留了两条 CoreAnimation 调试环境变量：`CA_DISABLE_INLINE_SDFS=1`（禁用内联 SDF 连续圆角渲染，导致全局 Dock/CC/通知卡片变直角）与 `CA_DISABLE_FILTER_MERGING=1`（破坏 `CABackdropLayer` 滤镜合并，导致开关控制中心时整个桌面与壁纸变黑）。
- **修复与实机验收**：移除上述两项调试环境变量（完整保留 `SpringBoard` 原有的 `CA_ASSERT_MAIN_THREAD_TRANSACTIONS=1` 以及 `itunescloudd`/`passd`/`storekitd`/`weatherd` 的 `DYLD_INSERT_LIBRARIES` 注入），通过 `scripts/appsync/sign_launchd_plist.py` 自检并重签 `launchd.plist.sig`（`7182 B`），`assemble_rootfs_overlay.py` 校验 `macho=33/33 sig=1/1 extra=17/17 OK`；当前 `NativeAdrenoMetal.bundle` 为 `37d0541`（`CDHash=1e83c1e6bd786fc6ad7ed5d0499cb7fbb5d4285b`），`bootimg-0.bin` `174.09 MiB <= 176 MiB`（`SHA256=150A53AFC11B6E9B72A8893BF03D505E0CAC1D5F831C036B0AAC95376E96D8FF`）。实机 10 fps 50 帧连拍（含桌面 Dock、下拉控制中心、展开态、收回瞬间与收回后）：
  - 底部程序坞 Dock、控制中心全部模块及锁屏通知卡片**全部恢复平滑连续大圆角**；
  - 客观亮度扫描 50 帧：`min_YAVG=111.03, max_YAVG=113.43`（**0 帧黑屏**）；
  - `GPU_LLCC mode=2, GPU_IFPC en=1, GPU_REC=0, fsr=0x400, BATT m_soc=99%, m_mv=4482 mV, m_ma=-33 mA`（按用户要求保持开机运行，不重启回 fastboot）。

## 七、物理横置专项修复：旋转 `IOSurface` `ShaderRead` 物理平面绑定（`wh1stl3/NativeMetal` `feat/enuma-a650 @ d68357f`）

- **现象**：用户物理横置设备后反馈控制中心、负一屏、App 资源库/多任务背景仍旋转 90° 拉伸，Spotlight/多任务部分圆角未修复，且横竖屏切换偶发卡顿。
- **根因**：对照 `nx789j-hakios-ios26`（`g56-v82-rotated-backdrop.patch`，MIT）Apple M4 旋转 `IOSurface` 语义：`RenderTarget` 写入逻辑 twin（`2560×1600`），而 `ShaderRead` 必须绑定物理平面（`1600×2560`），`QuartzCore` `CABackdropLayer` 模糊着色器自带 90° UV 旋转。此前 `NativeAdrenoMetalV2.mm` 在 `processTexSlot` / `_packA740Descriptor:` 中仍错误绑定逻辑 `_res`，导致背景被二次旋转拉伸；且只读 `ShaderRead` 包装落入 CPU NEON 16 MiB 像素转置造成切换卡顿。
- **修复**：在 `wh1stl3/NativeMetal`（`feat/enuma-a650 @ d68357f`，基于含 `c86f8ca` 的 `HEAD`）为 `NMV2Texture` 记录 `_gpuRotPhysWidth`/`_gpuRotPhysHeight`/`_gpuRotPhysBpr`；`_packA740Descriptor:` 与 `processTexSlot` 对旋转纹理采样改绑物理平面 `_gpuRotPhysView`；`nm_v2_append_texture_accesses` 对 `!isWrite` 补齐只读物理屏障；新增严格只读旋转 `IOSurface` 直绑物理平面快路径（跳过 CPU NEON shadow 拷贝）并加固 `dealloc` 防止别名双释。4 KiB 签名 **`CDHash=b67aefdaa1ae6194df2e31e5ebed95726d1a325f`**，`assemble_rootfs_overlay.py` `macho=33/33 sig=1/1 extra=17/17 OK`，`bootimg-0.bin` `174.09 MiB <= 176 MiB`（`SHA256=CE92E887B804AC41D49C93698CCE307652D54575AF150100DC95C282D1E2750A`）。
- **物理横置实机验收**：
  - 横屏桌面（`orient=3`）：四角饱满无黑角，Dock 平滑连续大圆角；
  - 负一屏（Today View）：模糊背景**100% 正立对齐、无 90° 旋转拉伸**，左侧卡片平滑圆角；
  - 控制中心：模糊背景**100% 正立对齐、无 90° 旋转拉伸**，模块全部平滑连续大圆角；
  - 多任务（App Switcher）：模糊背景**100% 正立对齐、无 90° 旋转拉伸**；
  - 横竖屏切换（`orient 1` → `auto`）：无卡死，`GPU_LLCC mode=2, GPU_IFPC en=1, GPU_REC=0, fsr=0x400, DPU_DIRECT flips=970 mfail=0, BATT m_soc=100%, m_mv=4458 mV, m_ma=-58 mA`（保持开机运行，未重启回 fastboot）。
