# 2026-12-27 App Store 新购 App 启动链路打通（auto_enroll + 内核页解密 pager + passd 注入）

状态：**已验证**（实机 `<enuma-serial>` / enuma；用户确认微信、Quark、抖音均可正常打开，重启后仍可正常打开）。

## 1. 现象与根因链

1. **新下载 App 的 SINF selector 与旧 `.cred` 不匹配**
   - 重装微信后 `redwood_fpdec.log`：`creds=1 insp=28 enc=28 unmatched=28 codes=unmatched_selector`；新包 selector 为 `<redacted-selector>`，已有 `.cred` 为旧 selector `<redacted-selector>`。
   - 参考仓 `nx789j-hakios-ios26` 的零 VM 机内机器授权（`redwood_fp_enroll`）可现场向 Apple `commerce/machine/authorize` 取 keybag 并解包写 `<user8>_<key8>.cred`。

2. **auto_enroll 触发与门禁**
   - `appstored` 侧新增 `rw_fp_maybe_trigger_auto_enroll()`（`rw_dd_capture_request_headers` 与 `DownloadDispatch` 两处触发），POST `http://127.0.0.1:6969/v1/fairplay/auto_enroll`。
   - 设备上已有旧 `.cred`，参考门禁 `existing_creds > 0 && !force` 会返回 `already_enrolled`，因此请求固定带 `force:true`，并用 `/private/var/mobile/Library/Caches/com.apple.appstored/rw_fp_enroll_<dsid>.done` 做跨重启一次性守卫（避免反复消耗机器授权次数）。

3. **cryptid=1 二进制在 spawn 时被原厂 AMFI 拒绝**
   - `launchd.log`：`FairPlay decryption failed on binary.` / `posix_spawn(...QuarkHD.app/QuarkHD) failed, error 0x50 - Authentication error`。
   - 参考仓用内核 `apple_protect_pager` 按页透明解密（`/dev/hakios_fp`，本仓 `6082749` 已移植 `package/fairplay/hakios_fairplay.c`），无需改盘。
   - 之前 pager 模式下 Quark 首次点开失败：一是安装刚完成、kqueue 扫描尚未注册完就点了「打开」的时序竞争；二是 `redwood_anisetted` 的 boot scan 未等 `/dev/hakios_fp` 就绪、`redwood_fpdec` AUTO 后端回落到离线解密。

4. **离线解密（写盘 + ldid 重签）对 App Store 应用包不可用**
   - 实测 `klog`：`System Policy: redwood_fpdec(...) deny(1) file-write-create .../RemoteNotification.fpdec...tmp`、`deny(1) file-write-unlink .../TodayWidget`。
   - 即 iOS 17 System Policy 禁止非 installd 进程改 App 包（`rename`/`open` 返回 `EPERM`，`fpdec` 报 `io_error stage=9 errno=1` / `resign_failed stage=13`）。此前 boot 扫描 `errors=67 codes=resign_failed,io_error` 即此原因。
   - 结论：enuma 现有内核必须走内核页解密（`--kernel-register`），不能走 `--offline-decrypt`。

5. **App Store「一直转圈」（passd FinanceKit SIGTRAP 崩溃循环导致 launchd 节流）**
   - `crash` 环与 `launchd.log`：`passd` 在 `FinanceKit+0x2d1920` 反复 `SIGTRAP`（`CoreDataProvider try!`），`service exceeded successive crash limit. launch will be throttled`。
   - 通过 `launchd.plist` 覆盖项的 `EnvironmentVariables` 给 `/System/Library/LaunchDaemons/com.apple.passd.plist` 注入 `DYLD_INSERT_LIBRARIES=/usr/lib/libredwood_store.dylib`（与 `locationd` shim 同一机制）；`libredwood_store.dylib` 内已有 `g_is_passd` 防护（NSPersistentStoreCoordinator 将 `com.apple.financed.*` 的 `NSXPCStore` 重定向内存 SQLite，FinanceKit/CloudStore 护栏）。
   - 注入后抖音云下载可正常开始（支付确认页可拉起）。

## 2. 本轮改动（Mac mini 源与本地 `.cache` overlay，均不入 Git）

- `Mac mini:~/enuma-icloud/src/redwood_anisetted.mm`（重编后 overlay `wifi-bin/redwood_anisetted`，sha256 `113f0b45...`）：
  - 移植 `redwood_fp_enroll.{h,cpp}`、`/v1/fairplay/enroll_status`、`/v1/fairplay/auto_enroll` 路由；
  - `run_scan_sync`/`run_bundle_sync` 显式传 `--kernel-register`（避免回落离线路径）；spawn 前等待 `/dev/hakios_fp` 可打开（最多 10 s，100×100 ms）；扫描超时 120 s → 600 s；启动日志加 `hakios_fp probe fd=.. errno=..`。
- `Mac mini:~/enuma-icloud/src/inject_store26.m` → overlay `appsync-lib/libredwood_store.dylib`（sha256 `b058d778...`）：
  - 新增 auto_enroll 触发（`force:true` + `.done` 一次性守卫）。
- overlay `system/xpc/launchd.plist`（sha256 `f23bfe65...`）与 `.sig`（`efaf4b92...`）：passd 条目增加 `EnvironmentVariables.DYLD_INSERT_LIBRARIES=/usr/lib/libredwood_store.dylib`，用 `scripts/appsync/sign_launchd_plist.py` 重签（byte-exact selftest PASS）。
- 重新 `assemble_rootfs_overlay.py`：`gpuaddon-nativemetal.bin` 32,248,472 B（56 entries）、`owner-trust-nativemetal.bundle` 62,608 B（33/33 Mach-O + 1/1 sig + 17/17 extra OK）。
- 内核未改（`6082749` 已含 `hakios_fairplay`）；`xnu-objects` 等全部复用。

## 3. 实机证据

- `redwood_store.log`：`zero-VM fp auto_enroll dsid=<redacted> pod=<redacted> http=200 bytes=107`
- `redwood_fpdec.log`（auto_enroll 之后）：`creds=3`、`unmatched=0`、`ok=68 err=0`
- 加固后连续两次开机扫描均成功（`/dev/hakios_fp` probe `fd=4`）：
  - `trigger=boot rc=0 bundles=5 decrypted_bundles=3 binaries=69 pages=454804 errors=0`
  - `statuses creds=3 insp=69 enc=69 unmatched=0 clear=0 ok=70 err=0 codes=`
  - item1：`{"binary":"QuarkHD","selector":"<redacted-selector>","pages":84072,"status":"ok"...}`
- `launchd.log`：`Successfully spawned Aweme[315] because launch job demand`（运行 76s 后 `exit(0)`）；`com.quark.browser.pad` 仅后台挂起时被 RunningBoard 正常终止（`0xdead10cc`）；`crash` 环无 App 崩溃记录；`status` 显示 `appsync=42`、`GPU busy=990`。
- 用户人工确认：**微信、Quark、抖音正常打开；重启后再次打开仍正常**。
- 最终镜像：`out/current/bootimg-0.bin` sha256 `9f96bbcbf1b648e6334ca732005a6b713979a1822955c0ef7ee3890d8c8c86ec`，182,546,432 B（174.09 MiB）。收尾按保电规则（当时 `m_ma=-400`）重启回 `fastboot`（`<enuma-serial>`）。

## 4. 遗留问题（待后续专项）

- **下载安装的 App 竖屏模式无法占满整个屏幕**（用户反馈，待查；微信/Quark/抖音等 App 竖屏显示未铺满 1600×2560 屏幕）。
- **App Store 中已安装 App 不显示「打开」而显示云下载图标**（与实际已安装状态不一致，与 FairPlay 无关）；疑为本地恢复/注册流程（`unixnu-appinst --boot-sync` 走 `LSApplicationWorkspace installApplication/registerApplication`，`enuma-ls-sync.log` 见到 `found=1 installed=0 registered=1`）未与 installd/appstored 安装记录对齐。
- `destinationd` 仍在 `FinanceKit+0x2261b4` 触发 SIGTRAP（与 `passd` 同源，非 App Store 主链路）。
- 若某次 boot scan 在 `/dev/hakios_fp` 就绪前触发，现已有 10 s 等待 + 显式 `--kernel-register`；仍建议后续在失败时短退避重试一次。
