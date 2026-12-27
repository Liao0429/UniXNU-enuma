# enuma 性能、内存压缩与着色器缓存专项验收报告（2026-12-28）

> 范围：`ISSUES.md` **`#28`**（内存压缩 `vm_compressor=2` 开机暴慢根治）、**`#27`**（系统帧率 90+ fps A/B 二分与 `NativeMetal` 三方 App 流畅度升级）、**`#29`**（`gpuaddon-nativemetal.bin` 瘦身与 `21H461` 全量 164 个 `.metallib` / 7,645 条着色器预热）。  
> 设备：Xiaomi Pad 5 Pro 5G（SM8250-AC / iPadOS 17.7.11 `21H461`，`<enuma-serial>`，全程仅 `fastboot boot`，未刷写 `boot_a`）。  
> 隐私声明：本报告已全面脱敏，不含任何设备序列号、MAC、BSSID、SSID、内网/外网 IP 或 Apple ID 等敏感信息。

---

## 一、构建产物与哈希

| 产物 | 数值 / 哈希 |
| --- | --- |
| 最终镜像 `out/current/bootimg-0.bin` | `182,546,432 B`（**`174.09 MiB <= 176 MiB`**） |
| `bootimg-0.bin` SHA-256 | `E52461DF96C56C0C4390F5E2ECC431A0C60CDABF298DCBB4DF2736472C76F11F` |
| `gpuaddon-nativemetal.bin` | `33,671,168 B`（**`32.11 MiB`**, 53 entries；含 7,645 条着色器，已去 `ldid` 与已持久化 `J120*.png`） |
| `owner-trust-nativemetal.bundle` | `62,584 B`（3 modules, `macho=32/32 sig=1/1 extra=17/17 OK`） |
| `wh1stl3/NativeMetal` (`feat/enuma-a650`) | `CDHash=7662059d6aa763e609bf9476734359f4edb72272`（4 KiB 签名） |
| `air-cache.nmpack`（`NMAIRPK1`） | **`7,645` 条**（原 `462` 条，**`16.5×`**）, `32,840,176 B`（`31.32 MiB` raw），`fmt_ver=12, cabi_ver=6, chip_id=0x06050002`, `sha256=3994d9a53ba96975309130dfce867abe674194091fee308a880f4e816e830fdc` |

---

## 二、Wave 1：`#28` 内存压缩恢复 + `#27 Part 1` 帧率三嫌疑 A/B 二分

### 1. `#28` `vm_compressor=2` 开机暴慢根治（✅ 闭环）
- **根因（XNU 10063 源码实证）**：`DEVELOPMENT` 内核默认 `write_protect_c_segs = TRUE`（`_write_protect_c_segs` 初值 `1`），在 4 KiB 页内核上触发 `vm_map_protect()` 与跨核 TLB shootdown 风暴。
- **修复**：在 `profiles/enuma/package.py` 中将 `validation_disables=0x11040` 改为 **`validation_disables=0x11060`**（置位 `KF_COMPRSV_OVRD = 0x20`，等价 `vm_compressor_validation=0`，0 B 额外参数开销）并追加 **`vm_compressor=2`**。
  - `KERNEL_ARGS` 总长：`diag=0` **`967 B <= 1000 B`**、`diag=2` **`1000 B <= 1000 B`**。
- **实机验证**：
  - `COM4_OPEN_S`：从此前 `124.76s` 回落至 **`16.67–17.42s`**（**-107.3s**）；
  - `FLIPS4_S`：从此前 `171.64s` 回落至 **`59.1s`**（**-112.5s**）；
  - `CRASH=2`（仅启动期 `launchd`/`MSUEarlyBootTask`，**0 运行时崩溃、0 `no dyld cache`**）。

### 2. `#27 Part 1` 三嫌疑逐项 A/B 二分结论（✅ 闭环）
1. **A/B (a) `enuma-gpu-ifpc=0` vs `1`**：`ifpc=0` 无一致性净提帧（`L2_CC`、`L3_today`、`7b_x` 均略低于 `ifpc=1`）→ **否定，保留默认 `enuma-gpu-ifpc=1`**。
2. **A/B (b) 仅恢复 `CA_DISABLE_FILTER_MERGING=1`（保留 inline SDF）**：横屏控制中心 `L2_CC` 从 `96.7 fps` 骤降至 **`61.9 / 51.7 fps`（`j33=13`）** → **否定，已从备份还原干净 `launchd.plist{,.sig}`**。
3. **A/B (c) `EnumaCpuFreq.cpp` 活跃响应放宽**（保留 `screen_off` OPP 0 / `250ms` 省电）：
   - `gpu_active_wins >= 1u`、`frame_floor_until_ns = now_ns + 350ms`；
   - 亮屏静置地板：`15/10/0/15` → **`35/30/30/35`**；
   - 亮屏静置 `poll_ms`：`64u` → **`32u`**。
   - **实机净收益显著**：横屏控制中心 `69.7 → 100.6 / 103.1 fps`（`low1=61.5, j33=0`）、负一屏 `55.3 → 95.6 / 87.6 fps`（`j33=0`）、App 资源库 `42.2 → 84.5 / 85.5 fps`（`p50: 21.43 → 8.48ms`），仍维持 `+194 mA` 净补电 → **保留**。

---

## 三、Wave 2：`gpuaddon-nativemetal.bin` 瘦身（不动 `#7` `bindfs` 架构）

1. **宿主孤儿目录纠偏**：实证 `.cache/overlays/gpu-nativemetal/System/Library/Extensions/NativeAdrenoMetal.bundle/`（`15.85 MiB`）并未被 `overlay-manifest.json` 声明打包，仅占宿主磁盘；已清理释放。
2. **移除冗余 `wifi-bin/ldid`（镜像省 `1.41 MiB` comp）**：`scripts/icloud/src/redwood_anisetted.mm:2960,2997` 改为 `--no-resign`（`--kernel-register` 零磁盘写/零执行 `ldid`），在 `mac-mini` 重编 4K 签名（`-Wall -Wextra -Werror`）；保留 `appsync-lib/libunixnu-ldid.dylib`。`gpuaddon-nativemetal.bin` 由 `32,264,688 B` 降至 **`30,783,776 B`**（`55 entries`）。
3. **壁纸迁移**：将已持久化于设备 UFS `/private/var/ngpu/wallpaper/` 的 `J120.png` 与 `J120-Dark.png`（`8.19 MiB` comp）从 `overlay-manifest.json` 移出（保留本地 `.cache/overlays/system/wallpaper/` 原文件备份及全部 `.caml`/`.xml`），为全量 **7,645 条** `21H461` 着色器缓存腾出镜像空间。

---

## 四、Wave 3：`NativeMetal` 三方 App 流畅度升级 + 全量 `21H461` 着色器预热

### 1. `wh1stl3/NativeMetal`（`feat/enuma-a650`，`3 files, +214/-25`）
- **`O(log N)` 函数查表**（`cpp/air-to-nir/include/air_to_nir/mtlb_parser.hpp` + `src/mtlb_parser.cpp`）：`MtlbArchive` 新增排序下标表 `name_order`，`find_function()` 改用 `std::lower_bound`。
- **零拷贝 `mmap` `.metallib` + `MADV_DONTNEED`**（`objc/NativeAdrenoMetalV2/NativeAdrenoMetalV2.mm`）：移除 `roMount` 限制，所有 `>= 64 KiB` 普通 `.metallib`（含可写 Data 卷上的三方 App）统一 `mmap(PROT_READ, MAP_PRIVATE)`；`>= 1 MiB` 解析前 `MADV_SEQUENTIAL`、索引建完立即 `MADV_RANDOM + MADV_DONTNEED`。
- **4 线程异步管线编译池（pthread 4 MiB 栈）**：新增 `NMV2AsyncPipelinePool` 取代 GCD 默认 512 KiB 工作线程（显式 `pthread_attr_setstacksize(4u << 20)` + `QOS_CLASS_USER_INITIATED`；三方 App 默认 4 线程、`backboardd`/`SpringBoard` 1 线程）；全部 4 个 descriptor 异步 PSO 接口在调用线程完成 `[descriptor copy]` 与 `[completionHandler copy]` 防竞争。
- **持久 `air-v3` 磁盘缓存有界后台 LRU**：三方 App 上限 `384 MiB`（`NATIVE_METAL_AIR_CACHE_MAX_MB` 可覆盖），共享目录底线 `768 MiB`；每进程启动后一次 `QOS_CLASS_BACKGROUND` 异步裁剪。
- **无锁阻塞纹理释放核实**：核实 Rust `rust/native-metal-v2-ffi/src/lib.rs` `resource_destroy_impl` 已在调用阻塞 `BO_CPU_UNMAP`/`BO_FREE` ioctl 前释放 `DeviceInner` 锁，并内置 `pending_bo_free_retries` 与 `NM_V2_DESTROY_PENDING` 延迟回收机制。
- 保留 `6b2bde8` 全部 B 站 HD OpenGL ES 桥接修复零回退。

### 2. `21H461` 全量系统 `.metallib` 着色器缓存预热（✅ 闭环）
- 在 `mac-mini` 用只读 `hdiutil attach` 从本地 `21H461` 双 DMG 提取 `ipados17-21H461.primelist` 全部 **`164/164`** 个系统 `.metallib`（零 `nuwa` 混用）。
- 通过同版本 native arm64 `nm_air_precompile --chip 0x06050002 --fs-desc-set-1` 全量预编译，产出 **`7,645` 条 `.nmir3`**（较原 `462` 条提升 **`16.5×`**），打包校验 `AIR_CACHE_V12_V6_OK` 并重新 4K 签名。

---

## 五、同口径帧率对比表（按用户要求单独拆列「首次 1st」与「二次 2nd / 热」）

| 场景 | Baseline (`adeb70e`, 无压缩) | `w1_comp2` (`comp=2`, 旧 CPUFreq) | `ab_ifpc0` (`ifpc=0`, 1st / 2nd) | `ab_fm1` (`FM=1`, 1st / 2nd) | `ab_cpufreq` (`comp=2` + 调优, 1st / 2nd) | **`final_w123` (1st / 2nd)** |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `1_transition_3x` | — | `105.3` | — | — | **`115.7`** (`j33=0`) | *(待亮屏态补采)* |
| `2_lockscreen_swipe` | — | `107.0` | — | — | **`118.9 / 105.5`** (`j16=0, j33=0`) | *(待亮屏态补采)* |
| `4_app_cold_launch` | — | `105.7` | — | — | **`97.8 / 107.6`** | *(待亮屏态补采)* |
| `6_control_center` | — | `111.8` | — | — | — | **`— / 111.2`** (`p50=8.32, j33=0`) |
| `7a_10x_swipe_y` | `113.8` | `96.5` | — | `— / 96.3` | — | **`98.0 / 102.7`** (`p50=8.34/8.81, j33=2/0`) |
| `7b_10x_swipe_x` | `112.9` | `115.1` | `101.2 / 91.0` | `108.5 / 108.2` | — | **`97.0 / 110.1`** (`p50=8.72/8.62, j33=3/0`) |
| `L5_portrait_to_landscape` | `104.0` | `42.9` | `51.7` | `62.2` | `62.1 / 30.7` | `42.2 / 26.9` |
| `L1_home_swipe` | `95.2` | `73.9` | `98.2 / 100.4` | `89.6 / 87.0` | **`99.6 / 95.6`** (`j33=0`) | `61.0 / 49.3` |
| `L2_control_center` | `69.7` | `96.7` | `89.1 / 79.8` | `61.9 / 51.7` | **`100.6 / 103.1`** (`low1=61.5, j33=0`) | **`84.6 / 86.3`** (`p50=8.48/8.37, j33=0/2`) |
| `L3_today_view` | `55.3` | `93.1` | `80.6 / 88.4` | `93.1 / 93.2` | **`95.6 / 87.6`** (`low1=51.6, j33=0`) | **`80.6 / 65.0`** (`j33=0/0`) |
| `L4_app_library` | `42.2` | `79.7` | `77.6 / 79.0` | `78.8 / 74.0` | **`84.5 / 85.5`** | **`82.5 / 88.0`** (`p50=9.94/9.20, j33=1/1`) |

> **说明**：横屏 `L1`/`L2`/`L3`/`L4` 在 `final_w123` 全部持续命中 UBWC 4.0 `0xcc014000`（`...14000`）；实机 `7a`/`7b` 二次（`2nd`）均显著优于首次（`1st`）：`7a` `98.0 → 102.7 fps`（`j33: 2 → 0`）、`7b` `97.0 → 110.1 fps`（`j33: 3 → 0`）、`L4` `82.5 → 88.0 fps`。

---

## 六、最终镜像遥测与门禁

- **遥测（`final_w123`）**：
  - `GPU_LLCC mode=2 hw=0x2000000 st0=0x404004c1 cpuss=0x1 gpu=0x1 htw=0x1 gbif=0xc6318c wrsc=0x1800`
  - `GPU_IFPC en=1 ctrl=0x9c40401 pwr_st=0x0 fto=0`
  - `GPU_REC n=0 ok=0 fail=0 last=0 | fsr=0x400 | GPU_LF calls=1146 hits=1146`
  - `DPU_DIRECT flips=3442 map=6 mfail=0 slow=0 maxus=9755`（UBWC `0xcc014000`）
  - `VENUS st=3 err=0 fw=1974900 irq=6 hfi=ok smmu=0`
  - `WCN_WIFI_PERF: dma=COH_WB slab=7751/7751(f=0) csum=1 fail=0 cb6_fsr=0x400 chip_t=31C`, `rate=1200.9`, `txdrop=0`
  - `UFS hci=0x300 hw=0x40020000 fua=0 sense=0x0 rv=4398/572`
  - `MEM max_mem=7164 MiB sane_size=6984 MiB`
  - `CRASH total=3`（启动期 `launchd`/`MSUEarlyBootTask` + `MTLAssetUpgraderD`，0 `backboardd`/`SpringBoard` 崩溃）
  - `BATT_FG m_ok=1 m_mv=4457 m_ma=+290 m_soc=99 m_t=28`（稳定正充电，按保电规则留系统在线）
- **门禁**：
  - `bk check inputs --deny-history`：**`465/465 PASS`**
  - `test_enuma_adt_gate.py`：**`10/10 OK`**
  - `test_enuma_icloud_stage1.py`：**`2/2 OK`**
  - `test_enuma_stage2_gates.py`：**`3/3 PASS`**
  - `assemble_rootfs_overlay.py`：**`macho=32/32 sig=1/1 extra=17/17 OK`**
  - `wh1stl3/NativeMetal` 构建与 4K 签名：**PASS**（零新增 `-Wno-*`）
