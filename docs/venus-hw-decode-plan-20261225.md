# SM8250-AC Venus 视频硬解（H.264 / HEVC）离线架构调研与分阶段实施方案

> 日期：2026-12-25 | 目标设备：`enuma`（Xiaomi Pad 5 Pro 5G，SM8250-AC / kona）| 系统：iPadOS 17.7.11 (`21H461`) | 状态：阶段 0 离线核查完成

## 1. 阶段 0：本地硬件拓扑（来自 `.cache/firmware/fdt-live.dts`）

| 项目 | 节点 / 属性 | 实板值 |
| --- | --- | --- |
| VIDC 核心与中断 | `qcom,vidc@aa00000` | `compatible = "qcom,msm-vidc", "qcom,kona-vidc"`，`reg = <0x0aa00000 0x100000>`，IRQ SPI `0xae`（**GIC INTID `206`** = `32 + 0xae`，level high） |
| Venus PIL / Core | `qcom,venus@aab0000` | `compatible = "qcom,pil-tz-generic"`，`reg = <0x0aab0000 0x2000>` |
| TrustZone PAS ID | `qcom,pas-id` | **`0x09`** |
| 保留内存（PIL） | `pil_video_region@86e00000` | `reg = <0x00 0x86e00000 0x00 0x500000>`（**5 MiB**，`no-map`，`phandle = 0x9c`） |
| 相邻保留内存核对 | `fdt-live.dts` | `pil_npu@86900000`（5 MiB）、`pil_video@86e00000`（5 MiB）、`pil_cvp@87300000`（5 MiB）、`pil_cdsp@87800000`（20 MiB）、`pil_slpi@88c00000`（47 MiB）、`pil_adsp@8bb00000`（37 MiB）——**零重叠** |
| 视频时钟控制器 | `qcom,videocc@abf0000` | `compatible = "qcom,videocc-kona-v2", "syscon"`，`reg = <0x0abf0000 0x10000>`，`vdd_mx=<0x69>`，`vdd_mm=<0x68>`，`cfg_ahb_clk=<gcc 0xcd>` |
| 关键时钟与频率 | `clocks` / `clock-names` | `gcc_video_axi0=<gcc 0xce>`、`xo=<videocc 0x0f>`、`core=<videocc 0x05>`（**200 MHz** `0x0bebc200`）、`ahb=<videocc 0x00>`（**200 MHz**）、`vcodec_clk=<videocc 0x02>` |
| 关键复位与 GDSC | `resets` / GDSCs | `video_axi_reset=<gcc 0x2b>`、`video_core_reset=<videocc 0x02>`；`mvs0c=0xabf0bf8`、`mvs0=0xabf0d18`、`mvs1=0xabf0d98`、`mvs1c=0xabf0c98` |
| SMMU-500 Context Bank | `non_secure_cb` (`venus_ns`) | SID **`0x2100`** mask **`0x400`**，IOVA 池 `0x25800000..0xe0000000`（`0xba800000`） |
| 安全 CB（仅记录） | `venus_sec_*` | `non_pixel=0x2104`、`bitstream=0x2101`、`pixel=0x2103` |
| 总线投票 | `msm-bus` | `vectors = <0x3f 0x200 0 0 / 0x3f 0x200 0 0x4a380>`（~304 MB/s 初始投票） |

## 2. 阶段 0：原厂 Venus 固件清单（已离线提取，零入库）

- 来源：`D:\AndroidPhoneStuff\enuma-fastboot-extracted-20261201\enuma_images_OS1.0.3.0.TKZCNXM_13.0\images\NON-HLOS.bin`（4K 扇区 FAT16，带 LFN `/image/venus.*` 目录项）。
- 本地暂存：`UniXNU-enuma/.cache/firmware/venus/`（`.gitignore:7:/.cache/` 已确认忽略，**严禁入库**）。
- 运行时加载方案：复用现有 `J716fFat16` + `native_ufs_part_find("modem_a"/"modem_b")` 从 UFS LUN 4 只读加载 `/image/venus.mdt` 与 `/image/venus.bXX`，**对 `boot.img` 零体积增量**（保持 `size_mib <= 176`）。

| 文件名 | 大小 (B) | SHA-256 (前 16 位) |
| --- | ---: | --- |
| `venus.mdt` | 8,220 | `739c2172846b74ea` |
| `venus.b00` | 692 | `7db9c355f1c3d681` |
| `venus.b01` | 7,528 | `355587ce562f7b26` |
| `venus.b02` | 300 | `f2525d1c67539ab9` |
| `venus.b03` | 20 | `5c810efcddb8df1e` |
| `venus.b04` | 20 | `256daa02632b4e3f` |
| `venus.b05` | 20 | `7a1b9d5dff73c702` |
| `venus.b06` | 20 | `c047e67c4b16a863` |
| `venus.b07` | 24 | `1881c2584c0e1886` |
| `venus.b08` | 16 | `17b5bbea81099aba` |
| `venus.b09` | 884,512 | `7d2a1b29c522989a` |
| `venus.b10` | 41,360 | `8760ab0897f050be` |
| `venus.b19` | 32 | `43b09596e1496809` |
| **合计 (13 文件)** | **942,752 (~921 KiB)** | 可完整装入 5 MiB `pil_video_region@86e00000` |

## 3. 阶段 0：21H461 VideoToolbox 接口核查与架构结论

- **红线声明**：**严禁**从 `nuwa` 跨用任何固件/源码资产（`nuwa` 为 SM8550 Iris 3.0，与 SM8250 Venus 5.x 硬件与固件均不兼容）；`nuwa` 的 `VtParavirt.cpp` / `VtHost.cpp` 仅作为开源协议设计参考（`BSD-2-Clause-Patent`），其文档明确注明目标为 **iPadOS 27 (`24A446`)** 的 `VideoToolboxParavirtualizationSupport.framework`。
- **21H461 现状核查**：
  - `COM4 ls` 对 `/System/Library/PrivateFrameworks/VideoToolboxParavirtualizationSupport.framework` 等系统目录返回 `ERR_PATH_DENIED`（受 `EnumaUsbCdc.cpp` 路径白名单限制）。
  - 本地磁盘未存放完整 `21H461` `dyld_shared_cache` 文件，故无法离线直接反汇编 `21H461` 的 `VideoToolbox.framework` 与 `VideoToolboxParavirtualizationSupport.framework`。
- **阶段 3 实施策略**：
  1. 阶段 1/2 完全独立于 `VideoToolbox` 版本（纯内核驱动 `EnumaVenus.{h,cpp}` + `COM4 venus` / `COM4 venus-test` 闭环）。
  2. 阶段 3 优先确认 `21H461` 运行时是否存在 `VideoToolboxParavirtualizationSupport.framework`（若存在则走纯内核 `AppleVideoToolboxParavirtualizationDriver` + `'vtpv'` FigAtom 桥接；若不存在则走 `IOUserClient` + 4 KiB 签名用户态 `VTDecoder` 插件并同步 trust bundle）。

## 4. 软件栈架构

```text
iPadOS App (Safari / Bilibili / Photos)
  └─ VideoToolbox.framework
       └─ AppleVideoToolboxParavirtualizationDriver ('vtpv') 或 4 KiB 签名用户态插件
            └─ IOService / 内核驱动: EnumaVenus (门控 enuma-venus=1，默认 0)
                 ├─ videocc@abf0000 GDSC/xo/core/ahb (200 MHz) + PAS 0x09 TzBoot
                 ├─ UFS LUN 4 modem_a/modem_b 只读加载 /image/venus.mdt + .bXX
                 ├─ ARM SMMU-500 venus_ns (SID 0x2100) 独立 Context Bank
                 └─ HFI Gen1 共享环队列 (CMD / MSG / DBG)
                      └─ 输出 NV12 IOSurface (dc civac) → NativeMetal BT.709 直采
```

## 5. 分阶段实施路线与实机验收结果

- **阶段 0（已完成，`91e7387`）**：固件提取（13 文件，921 KiB，`.cache/` 隔离）、`fdt-live.dts` 地址/时钟/GDSC/IRQ/SMMU 核对、21H461 VideoToolbox 接口核查与策略定稿。
- **阶段 1（实机全绿，已提交：`uefi-enuma` `3856e8f` + `UniXNU-enuma` `19a43e0`）**：
  - `uefi-enuma` `ArmSmmuDetachLib.c:382` 共享 CB8 1:1 bypass 覆盖 `venus_ns` SID `0x2100`/`0x2500`（零改 UEFI 菜单超时与内存布局）。
  - `EnumaVenus.{h,cpp}`（门控 `enuma-venus=1`，默认 `0`）：先启 `GCC_VIDEO_{AHB,XO,AXI0}` + `VIDEOCC` `mvs0c`/`mvs0`（fail-closed 保护），UFS LUN 4 `modem_a/modem_b` 只读加载 20 段 `venus.mdt` + `.bXX`（**`1,974,900 B`，对 `boot.img` 0 字节增量**），TrustZone `PAS 0x09`（`INIT`/`MEM`/`AUTH_AND_RESET` 全部 **`rc=0`**），6 参数 ABI 挂接 `GIC SPI 206`（`rc=0x0`），`1 MiB` 对齐 `UC_REGION_ADDR`，`sm8250_reg_preset`（`0x000B0088=0`），`4096 B` MSG 队列接收缓冲。
  - **实机 `COM4 venus` 遥测**：`VENUS st=3 err=0 fw=1974900 irq=4 hfi=ok smmu=0 ctrl=0x40000001 pas=0`；`SMMU venus_ns(0x2100) found=1 slot=77 smr=0x80002100 s2cr=0x00000008 gfsr=0x00000000`。
  - **零回归**：`GPU st=10 pub=1 ok=55 err=0`、`UFS sense=0x0 rv=1758/450`、`USB disc=0 vd=0`、`T=40/36/28 th=0`。
- **阶段 2（已完成 10/10 会话闭环与 `SEQUENCE_CHANGED`/`EBD`/`FBD` 实机验证，待收尾非零 NV12 CRC32）**：
  - 修复并对齐上游 Linux `drivers/media/platform/qcom/venus/{hfi_cmds.h,hfi_helper.h,hfi_msgs.h,hfi_cmds.c,vdec.c,helpers.c}` 全部 V6/Iris2 协议定义：
    - `ENUMA_HFI_CMD_SYS_SET_PROPERTY=0x10005`、`GET_PROPERTY=0x10006`（根治此前误发 `0x10005` 引发的 `CTRL_STATUS=0x3` 与 `CMD read_idx` 停滞）；
    - `ENUMA_HFI_VIDEO_CODEC_HEVC=0x2000`、`ETB=60 B`、`FTB stream_id=0/1`、`sys_image_version` `str_off=16`（完整读取 `14:VIDEO.VPU.1.0-00099-PROD-1`）、`FBD` 偏移 `+20/+52/+56/+80`；
    - `HFI_PROPERTY_SYS_CODEC_POWER_PLANE_CTRL=0`、双端口 UBWC DPB (`OUTPUT`, `0x8002`) + 线性 NV12 OPB (`OUTPUT2`, `0x02`)、`WORK_MODE=1`、`WORK_ROUTE=4`、`MULTI_STREAM`、`PLANE_CONSTRAINTS (0x201002)`、`BUFFER_COUNT_ACTUAL`、`BUFFER_SIZE_ACTUAL`、`BUFFER_REQUIREMENTS (0x202001)` 自动分配内部缓冲；
    - 修复 `IOBufferMemoryDescriptor::inTaskWithPhysicalMask` 掩码误清第 29 位（`0xDFFFF000ULL → 0xFFFFF000ULL`），稳定 `ib=3`；
    - 内置 `ffmpeg` 生成的 `128×128` H.264 Baseline Annex-B IDR 测试帧（`EnumaVenusTestFrame.h`，`2,662 B`，帧头 `00 00 00 01 67`）与 4 槽独立 `DPB`/`OPB` 缓冲池。
  - **实机 `COM4 venus` 遥测**：`VENUS st=3 err=0 fw=1974900 irq=5 hfi=ok smmu=0 ctrl=0x40000001 pas=0 ver=14:VIDEO.VPU.1.0-00099-PROD-1`。
  - **实机 `COM4 venus-test` 遥测（`task-5735` & `task-5822`）**：
    - `cyc=10/10 last=0 ib=3 ld=0 st=0 irq=58 c=298/298 m=1138/1138 cs=0x40000001`（`tr=[21001:2/1008 221009:1 221001:0 221002:0 21001:1000003/1000002 221007:0 221008:0 221008:1 221003:0 22100a:0]`）：**10/10 会话开闭零泄漏、`LOAD_RESOURCES=0`、`START=0`、硬件解析 H.264 SPS/PPS/IDR 触发 `SEQUENCE_CHANGED (0x1000003/0x1000002)`、返回 `EBD (0x221007)` + `FBD(0/1) (0x221008)`、`STOP=0`、`RELEASE_RES=0`、`SESSION_END=0`、`smmu=0`、零 panic**。
    - `0xFFFFF000ULL` 修复后稳定 `ib=3 ld=0 st=0 irq=96 c=516/516 m=1572/1572 cs=0x40000001`（`EBD×4`）；在 `0x1000003` 内尝试二次重查 `BUFFER_REQUIREMENTS`（`ib=5`）返回 `21001:1/11`，后续收尾仅需在重配路径避免重复 `SET_BUFFERS`、按 `OUTPUT`/`OUTPUT2` 精确补齐 `DPB` 槽位即可拿到非零线性 NV12 `FBD` 与 CRC32。
- **阶段 3（分支 A 实机打通！`21H461` 原生 `VtParavirt + VtHost + VtWire + EnumaVenusMedia` 双向握手成功）**：
  - **实播复核实锤分支 A**：此前仅在桌面与点 Dock 时查询 `COM4 vtpv` 为 `opens=0`；启动内置 Safari 后，实机 `COM4 vtpv` 立即上报 **`VTPV stage=2 opens=1 msgs=0 pid=331 sel=0`**，实锤 iPadOS 17.7.11 (`21H461`) 原生内置 `AppleVideoToolboxParavirtualizationDriver` 通道！
  - **芯片无关协议复用（严守许可与红线）**：按 `BSD-2-Clause-Patent`（`IrisMedia.h` 为 `GPL-2.0-only`）仅复用 `pubglite55-UniXNU-nuwa/drivers/QcomIris/kernel/{VtParavirt.cpp,VtHost.cpp,VtWire.h,IrisMedia.h}`（零 `nuwa` 硬件/固件资产），新增 `package/video/EnumaVenusMedia.cpp` 实现 8 函数 `IrisMedia.h` 解码器抽象接口对接 `EnumaVenus` HFI V6（`enuma-venus=1` 门控，默认 `0` 关闭，零 `-Wno-*`）。
  - **实机双向握手验收（内置 Safari 启动后）**：
    - `BEFORE SAFARI`: `VENUS st=3 err=0 fw=1974900 irq=6 hfi=ok smmu=0 ctrl=0x40000001 pas=0 ver=14:VIDEO.VPU.1.0-00099-PROD-1`、`VTPV stage=2 opens=0 msgs=0 sent=0 drop=0 sel0=0 sel3=0 sess=0 in=0 out=0 err=0(0:0)`
    - `AFTER SAFARI`: **`VTPV stage=2 opens=1 msgs=1 sent=1 drop=0 sel0=1 sel3=1 sess=0 in=0 out=0 err=0(0:0)`**（Safari/`WebKit.GPU` 完成 `IOUserClient` 打开、缓冲/队列映射 `sel0=1`、发送 `'vtpv'` `decs` 发现请求 `sel3=1` 并零丢包收到 `VtHost` 应答 `sent=1 drop=0 err=0(0:0)`）。
    - 全栈零回归：`DPU_DIRECT flips=638 map=6 mfail=0 slow=0 maxus=8365`、`smmu=0`、零崩溃。
  - **阶段 2 闭环验收（`0ebe24b`）**：
    - 根因：① 物理 DMA 缓冲落在 `venus_ns` 上限 `0xE0000000` 之上（`0xe1f0d000/e1f1d000/e301b000`），触发 `NOC error: isr_status:0x40, PC1:0xdeadbead`；② CB8 Stage-1 页表项缺 `AP[2:1]=0b01`（`CB_FSR=0x80000408`）。
    - 修复：在 `EnumaVenus.cpp` 启用共享 SMMU-500 CB8 Stage-1（`T0SZ=30` 恒等映射保护音频与 `hfi_pa`，`0x26000000..0x35FFFFFF` 256 MiB 专用 Venus IOVA 池，`kSmmuDescApRw = 1ULL << 6`）。
    - 实机连续两次 `COM4 venus-test` 完全一致：`cyc=10/10 last=0 ib=5 ld=0 st=0 ebd=0 fbd=0 b=147456 off=0 nz=115199 ny=64000 nuv=26879 crc=0x0b30e7af evt=1(0x1000003) cs=0x40000001 pa=0x26669000/26679000/26879000 smmu=0`；共享 CB8 音频 `AUDIO st=5 amps=8/8 lpass=5 AUDIO_HALO ok=8/8` 零回归。
  - **阶段 3 零拷贝分发器上线（`11bf52a`）**：
    - 完成跨仓核查（`pubglite55-UniXNU-nuwa` / `Kerfand-UniXNU-fuxi` `IrisMedia.cpp`）：修正 `iris_media_card()` 含 `"decoder"`、`IocEnumFramesizes type=3`、`IocQuerybuf plane.length`、无锁 `MediaEvtDqbuf`；`CAPTURE` 返回 `fmt->height = h_align` 对齐 `VtHost.cpp:900` 线性 NV12 色度偏移。
    - 新增 `enuma_venus_encode_etb_ts()` / `enuma_venus_parse_fbd()`（`test_venus` ASan+UBSan PASS）、`enuma_venus_pause_rx()` 与 `EnumaVenusMedia.cpp` 后台 HFI RX 事件分发线程 + CB8 零拷贝映射。
    - 实机复核：`venus-test` 与 RX 线程共存通过（`crc=0x0b30e7af smmu=0`）；内置 Safari 启动 `VTPV stage=2 opens=1 msgs=1 sent=1 drop=0 sel0=1 sel3=1 sess=0 in=0 out=0 err=0(0:0)`（`DPU_DIRECT flips=1067 mfail=0 slow=0`）。
  - **阶段 3 1080p 真硬解闭环与 30 分钟长稳验收（`05eed6a` + `2053937` + `8de83ea`）**：
    - `05eed6a`：按上游 Linux `hfi_helper.h` 修正 HFI V6 `struct hfi_buffer_requirements` 真实 `count_min` 偏移 **`+12`（`hold_count`）**，`IntBuf.size` 保留原始 `bsize`，`finish_capture_reconf_locked()` 补发 `INPUT` 与更新后 `OUTPUT` 计数并在 `SESSION_CONTINUE` 前保活 `mvs0`；`CaptureInFlight` 提至 `20`，`EnumaUsbCdc.cpp` 新增 `VMEDIA2` 遥测；实机打通 1080p `in=1774 out=1774 cp=1774 drp=0 err=0(0:0)`。
    - `2053937`：实现 `CidDecDisplayDelayEnable`/`CidDecDisplayDelay` → `ENUMA_HFI_PROP_PARAM_VDEC_OUTPUT_ORDER (0x01203005)` = `DECODE (0x01000002)` + `WORK_MODE_1`，根治 `VtHost` 解码序 `frame` ID 与 Venus 显示序 POC 重排错配导致的画面乱序抽搐（`test_venus.c` 补齐单测）。
    - `8de83ea`：按上游 Linux `videocc-sm8250.c` / `CLK_ALPHA_PLL_TYPE_LUCID`（`OPMODE=0x38, ALPHA_VAL=0x40, CAL_L_VAL=0x44, USER_CTL_U1=0`）锁频 **`VIDEO_PLL0` 720 MHz** 并切换 **`MVS0 RCG`（`0x100101`）**，根治此前 `19.2 MHz` `bi_tcxo` 回退时钟导致的 `15 FPS` 半速与每 `30s/~900 帧` 断流卡停；去掉 `VtHost.cpp` 重复 capture cache flush 并补充 `pll/rcg/lm/de/ic` 遥测。
    - **实机长稳遥测（内置 Safari 1080p B 站实播 30+ 分钟）**：
      - `VTPV stage=2 opens=7 msgs=139666 sent=139691 drop=0 sel0=37 sel3=139666 sess=8 in=45967 out=45940 dir=0 cp=45940 drp=27 err=0(0:0) lm=0x6466696e de=0 ic=15`
      - `VENUS st=3 err=0 fw=1974900 irq=179425 hfi=ok smmu=0 ctrl=0x40000001 pas=0 ver=14:VIDEO.VPU.1.0-00099-PROD-1`
      - `VMEDIA seq=15 ebd=45968 fbd0=0 fbd1=45952(nz=45941) dpb=8/3153920 opb=10/3133440 err=0x0`
      - `VMEDIA2 etb_tx=45967 ftb_tx=46112 sfail=0x0/0x0 pll=0xd8000007 rcg=0x100101`
      - 实测温度与电量：`soc_max=50.2°C`、`gpu=49.4°C`、`batt m_soc=99 m_mv=4471 m_ma=+314 m_t=28°C`（净补电）；Webcam 逐帧核验 `25.0 FPS` 满速推进、无乱序抽搐、无偏绿、无花屏。
    - **收口门禁**：`test_venus`（`-std=c11 -Wall -Wextra -Werror -fsanitize=address,undefined`）PASS、`scripts/test_enuma_adt_gate.py` 10/10 PASS、`bk check inputs --deny-history` 458/458 PASS；默认保持 `enuma-venus=0`。
    - **同场景硬解 vs 软解 A/B 对比（同一内核 `8de83ea`、内置 Safari 1080p B 站视频、`KTZ8866 lvl=591`、`USB ICL=1500 mA`）**：
      | 指标 | Venus 硬解（`enuma-venus=1`，稳态 `T=40..90s`） | 软解（`enuma-venus=0`，`T=0..90s`） | 差异（硬解 vs 软解） |
      | --- | ---: | ---: | ---: |
      | `DPU_DIRECT` flips/s | **25.6 fps** | 119.3 fps | **-78.5%（4.66× 更低）** |
      | `GPU busy` 均值 / 峰值 | **136.7 / 800** | 274.5 / 934 | **-50.2%（2.0× 更低）** |
      | `gpu` 温度均值 / 峰值 | **47.5°C / 50.6°C** | 49.3°C / 51.0°C | **-1.8°C** |
      | `wlan` 温度均值 / 峰值 | **44.6°C / 47.5°C** | 47.6°C / 49.4°C | **-3.0°C** |
      | `batt` 温度均值（起→止） | **27.7°C**（27→28°C） | 29.2°C（29→30°C） | **-1.5°C** |
      | `soc_max` 均值 / 峰值 | 50.8°C / 51.1°C | 50.6°C / 51.1°C | +0.2°C（均触及调频稳态） |
      | `CPU` 均值 (S/G/P/L3 MHz) | 1804 / 2419 / 3187 / 1612 | 1689 / 2290 / 2978 / 1612 | 均处于高频（受 `vt-direct=0` 拷贝与 `EnumaCpuFreq` 策略影响） |
      | `m_ma` 均值（范围） | -259.2 mA（-321..-217） | -245.8 mA（-318..-221） | 接近（差 13.4 mA；后续 `vt-direct=1` 零拷贝 + 降 CPU 提频可进一步省电） |

## 6. 关键风险与缓解

1. **SM8250-AC `videocc` 与 `vdd_mm` 票据**：严格使用 `fdt-live.dts` 实板参数（200 MHz `core`/`ahb`）。
2. **`KERNEL_ARGS` 1000 B 上限**：目前 `KERNEL_ARGS` 已达 `999/1000 B`；测试 `enuma-venus=1` 仅在临时 `out/boot-venus-*.img` 重包镜像中替换可选参数（如 `armcpu-psci-idle=0`），不破坏默认镜像。
3. **默认关闭门控**：确认全链路稳定零回归前，默认镜像保持 `enuma-venus=0`。
