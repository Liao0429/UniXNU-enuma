# enuma 哔哩哔哩 HD 黑屏根治（`#26`）与 Wi-Fi 40 MiB `COH_WB` Slab 5 轮并发吞吐补测（`#14`）验收报告（2026-12-27）

> 设备：`enuma`（Xiaomi Pad 5 Pro 5G / SM8250-AC / `<enuma-serial>`）｜系统：iPadOS 17.7.11（`21H461` / XNU 10063）
> 全程仅使用 `fastboot -s <enuma-serial> boot`（未刷写 `boot_a` 或任何 UFS 分区）；所有构建均在 `ext4` 绑定挂载 `.bk-cache`/`.bk-work` 上完成。

## 一、`#26` 哔哩哔哩 HD 视频画面全黑（✅ 已闭环）

### 根因定位（跨仓对照 + 实机轨迹）
1. **内核 `AGXAccelerator` 缺失 OpenGL ES Metal 桥接属性**：`package/gpu/EnumaGpuAccelerator.cpp` 此前仅发布 `MetalPluginName`/`MetalPluginClassName`，未发布 `IOGLESMetalBundleName` / `IOGLBundleName`（`"AppleMetalGLRenderer"`）与 `IOGLESDefaultUseMetal = true`（对照 `nx789j-hakios-ios26` `MiniIOMobileFramebuffer.cpp:3658-3711` 与 `UniXNU-sheng@ff263d6`）。导致 B 站 HD 播放器（`bili-hd2`）在 `IJKMTLYUVQuadRender` PSO 编译通过后，未触发任何 `commandBuffer` / `renderCommandEncoder` / `IOSurface` 纹理绑定。
2. **GLESIR 顶点裁剪空间 Z 未重映射 + 私有 GL 图元受限**：`wh1stl3/NativeMetal`（`feat/enuma-a650`）调用 `libGLVMPlugin` 生成 `bitcodeType == 3`（GLESIR）顶点着色器后，未对 `air.position.z` 执行 `0.5 * (z + w)` 重映射（参考 `Kerfand-UniXNU-fuxi@edb3f54` `nbGLRemapDepth` 与 `nx789j` `g37-v58-frontend.patch`），导致 OpenGL `[-w, w]` 视频四边形被 Metal `[0, w]` 裁剪；同时 `supportsPrimitiveType:` 此前仅放行 `<= MTLPrimitiveTypeTriangleStrip`，未放行 `5`（`GL_LINE_LOOP`）/`6`（`GL_TRIANGLE_FAN`）。
3. **前置兼容修复保留**：保留本轮 Round 1（`curSeed == 0u || _ycbcrConvertFmt != 0u`、`NM_FMT_YCBCR_P010`、`520/525/540/543`）与 Round 3（`/usr/lib/libLLVM.dylib` 兜底、`maxFramebufferStorageBits -> 1024`、`canGenerateMipmapLevels -> NO`、`openGLModeEnabled` 传递、`yInvert`）修复，彻底清除全部临时诊断探针。

### 修改范围
- `UniXNU-enuma/package/gpu/EnumaGpuAccelerator.cpp`：发布 `IOGLESMetalBundleName="AppleMetalGLRenderer"`、`IOGLBundleName="AppleMetalGLRenderer"`、`IOGLESDefaultUseMetal=true` 并输出 `gles=%d/%d/%d`。
- `wh1stl3/NativeMetal`（`feat/enuma-a650`）：`objc/NativeAdrenoMetalV2/NativeAdrenoMetalV2.mm` 新增 `nm_v2_glir_remap_depth`、`supportsPrimitiveType:` 放行 `<= 6u`，保留 Round 1/3 修复并清除全部临时探针；4K 签名 **`CDHash=05db619911cd891afb3ef69a729dbff00a892a9f`**。

### 实机验收结果
- **视频画面**：`webcam` 连续多帧确认哔哩哔哩 HD 视频画面清晰、色彩准确、动态播放正常（倒计时帧 → 字幕变化帧 → `orient 3` 与 `orient auto` 正立画面均正常无黑屏）。
- **解码与渲染遥测**：
  - `VTPV stage=2 opens=2 msgs=704 sent=704 drop=0 sel0=2 sel3=704 sess=2 in=231 out=230 dir=0 cp=230 drp=1 err=0(0:0)`
  - `GPU_REC n=0 ok=0 fail=0 last=0 | fsr=0x400 | GPU_LLCC mode=2 | GPU_IFPC en=1 fto=0 | GPU_LF calls=20540 hits=20540`
  - `DPU_DIRECT flips=5036 map=12 mfail=0 slow=0 maxus=9744`
  - `CRASH total=4`（仅启动期 `launchd`/`MSUEarlyBootTask` 及 `MTLAssetUpgraderD`/`MediaRemoteUI`，0 `backboardd`/`SpringBoard`/`bili-hd2` 崩溃）

## 二、`#14` Wi-Fi 40 MiB `COH_WB` O(1) Slab 5 轮 TCP 并发吞吐补测（✅ 已闭环）

在局域网 `mac-mini`（端口 `18081`）起临时 Python TCP 测速服务端（逐流精确记录 `t0`/`t1`/字节数，测完立即停服并清理全部临时文件与测试二进制），以 `2 MiB` Socket 缓冲跑 5 轮单流（`32 MiB`/轮）+ 5 轮 4 并发流（`4×32 MiB = 128 MiB`/轮）DL/UL，与此前基线同口径对比：

| 测试口径 | 基线（均值 / 峰值） | 40 MiB `COH_WB` O(1) Slab 本轮（5 轮均值 / 峰值） | 变化 |
| --- | ---: | ---: | ---: |
| 单流 DL（`S1_DL`） | `300.5–309.1 / 411.6 Mbps` | **`348.8 / 458.2 Mbps`**（稳态 R2–R5 均值 **`406.9 Mbps`**） | **`+12.8%..+16.1%`**（稳态 **`+31.6%`**） |
| 单流 UL（`S1_UL`） | `145.4–319.4 / 440.5 Mbps` | **`410.1 / 424.1 Mbps`**（5 轮极稳 `398.8–424.1`） | **`+28.4%..+182.1%`** |
| 4 并发流 DL（`P4_DL`） | `348.8 / 386.2 Mbps` | **`387.3 / 409.4 Mbps`**（`338.2–409.4`） | **`+11.0%`** |
| 4 并发流 UL（`P4_UL`） | `86.1 / 96.0 Mbps` | **`397.1 / 433.1 Mbps`**（`363.7–433.1`） | **`4.61× (+361.2%)`** |

- **逐轮明细**：
  - `S1_DL`：`[116.5, 363.8, 379.4, 426.1, 458.2]` Mbps
  - `S1_UL`：`[406.3, 398.8, 424.1, 408.6, 412.5]` Mbps
  - `P4_DL`：`[338.2, 409.4, 386.0, 397.2, 406.0]` Mbps
  - `P4_UL`：`[363.7, 433.1, 386.5, 378.4, 423.7]` Mbps
- **Wi-Fi 遥测（50/50 传输后）**：`dma=COH_WB slab=11726/11726(f=0) csum=1 pool_hit=1314930 pool_miss=11726 pool_kb=4844(4053) live_dma=11726 peak_dma=11726 fail=0 where=0/0 cb6_fsr=0x400 chip_t=33C wrk=22/1354us/y0`，`rate=1200.9 Mbps`，`in=618210 out=665860(txdrop=0)`。
- **零残留**：临时服务端与脚本已停止删除，干净 `enuma-ls-sync` 已还原并重新生成最终 `out/current/bootimg-0.bin`（`182,546,432 B`，`174.09 MiB <= 176 MiB`）。

## 三、门禁与收尾
- `assemble_rootfs_overlay.py`：`gpuaddon-nativemetal.bin` `32,264,688 B`（56 entries），`owner-trust-nativemetal.bundle` `62,608 B`（3 modules, `macho=33/33 sig=1/1 extra=17/17 OK`）。
- `bk check inputs --deny-history`：**PASS**；`test_enuma_adt_gate.py`：**OK**；`test_enuma_stage2_gates.py`：**3/3 PASS**。
- `ISSUES.md`：已删除 `#26` 与 `#14`，其余未闭环项（含 `#27`–`#30`）原封保留。

## 四、后续根治：B 站 HD 播 2 秒卡死 / 闪两下绿帧 / `dinv` 退回与整屏卡住（✅ 60 秒实机闭环）

### 根因定位（`Gemini Neon (High)` 跨仓深度审计）
1. **HFI 共享队列 Cache 一致性竞态（主因）**：`EnumaVenus.cpp` 此前将 1 MiB HFI 共享队列 `g_hfi_va` 映射为 Normal WB Cacheable，且 `venus_dcache_clean_inv()` 从低地址升序刷新——先刷出 `cq->write_idx`（`+0x4C`），后刷 CMD 数据区（`+0x1000..`）；同时 `cq->read_idx`/`write_idx`/`mq->rx_req`（`0x48`/`0x4C`/`0x70`）与 `mq->read_idx`/`write_idx`（`0x80`/`0x84`）同处 64B 缓存行伪共享。写游标接近 64 KiB 尾部时 Venus 读到未刷出数据直接吞掉 `ETB`（实测 `etb_tx=551, ebd=547, fbd1=547` 正好泄漏 `OutputBuffers=4` 死锁），缺失参考帧在零初始化 DPB 上渲染出全零 NV12 绿帧。
2. **`iris_media_close` 零等待释放活跃 DMA + `IocStreamoff` 提前解映射 SMMU**：`s->closing = true` 提前让 `wait_sync_locked()` 0ms 返回，`IocStreamoff(TypeCaptureMplane)` 未等 `STOP_DONE` 即解映射 `s->cap[i]`，在 `dinv` 退出后污染固件状态机并拖死合成链路。
3. **DPB 零余量**：`finish_capture_reconf_locked()` 此前按最小要求分配（实测 `8`），缺乏 `+2` 余量。

### 修复范围（仅 `UniXNU-enuma`）
- `package/video/EnumaVenusCore.c`：`enuma_hfi_init_queue_table()` 改用 32 位 `volatile uint32_t` 清零（避免 arm64 `dc zva` 在 WC/NC 内存触发异常）；`enuma_hfi_queue_write()`/`read()` 全程 `volatile` 访问并在更新 `write_idx`/`read_idx` 前后加 `dsb sy`。
- `package/video/EnumaVenus.cpp`：先对 WB 别名一次性清零并 `dc civac`，再通过 `venus_map_dram_wc()` 建立 WC/NC 映射（`g_hfi_nc_desc`/`g_hfi_nc_map`）；删除所有热路径 `venus_dcache_clean_inv(g_hfi_va, ...)`，改为 `dsb sy` + `H2ASOFTINT`。
- `package/video/EnumaVenusMedia.cpp`：`wait_sync_locked()` 增加 `allow_closing`（`iris_media_close()` 三处传 `true` 等待 `STOP_DONE`/`REL_RES_DONE`/`END_DONE`）；`IocStreamoff(TypeCaptureMplane)` 延迟解映射至 `iris_media_close()`；`dpb_slots` 增加 `+2` 余量（最小 `10`）。
- `package/video/VtHost.cpp`：保留 Round A/B 的 `!bytesused` 防护、`captureStartedAt` 修正后的 `sync unblock` 兜底与 `dfin`/`draining`/`stopping` 跳过 `direct` requeue 防护。
- `package/video/EnumaVenusMedia.cpp`：保留 Round A 对 `HFI_BUFFERFLAG_DATACORRUPT | HFI_BUFFERFLAG_DROP_FRAME` 的过滤。

### 60 秒连续实机验收（`1080p` `vt-direct=1` 零拷贝，免费长视频《我不会难过》）
| 采样点 | `VTPV in/out` | `VMEDIA etb_tx / ebd / fbd0 / fbd1(nz)` | `sync unblock` / `dinv` | `smmu` / `err` / `GPU_REC` |
| --- | --- | --- | --- | --- |
| `T=5s` | `136 / 135` (`dir=1, cp=120`) | `186 / 186 / 10 / 196(186)` | `0 / 0` | `0 / 0(0:0) / 0` |
| `T=25s` | `870 / 869` (`dir=1, cp=120`) | `904 / 904 / 10 / 914(904)` | `0 / 0` | `0 / 0(0:0) / 0` |
| `T=60s` | **`1917 / 1916`** (`dir=1, cp=120`) | **`1957 / 1957 / 10 / 1967(1957)`** | **`0 / 0`** | **`0 / 0(0:0) / 0`** |

- `webcam` 连续三帧（`t=5s` / `t=25s` / `t=60s`）画面清晰、色彩鲜艳、歌词连续推进，**零卡死、零绿帧、零黑屏、零自动熄屏（`lvl=1207` 保持）**。
- `GPU_LF 10946/10946`、`fsr=0x400`、`DPU_DIRECT flips=6582 mfail=0 slow=0`、`sfail=0x0/0x0`。
- 主机单测：`test_venus`（ASan+UBSan+`-Wall -Wextra -Werror`）**ALL VENUS CORE UNIT TESTS PASSED**；镜像 `182,546,432 B`（`174.09 MiB <= 176 MiB`）。
