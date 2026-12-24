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
- **阶段 2（已落地并实机读取固件版本串，`SFR` 实证）**：
  - 新增 HFI V6 会话生命周期编码器（`SESSION_INIT`/`SESSION_END`/`LOAD_RESOURCES`/`START`/`STOP`/`RELEASE_RESOURCES`/`ETB`/`FTB`）与 IEEE CRC32；内置 `64×64` H.264 Annex-B IDR 测试帧（`EnumaVenusTestFrame.h`，`1,695 B`）；新增 `COM4 venus-test` 与 `SYS_INIT` 顺序修复 + `SFR` 诊断导出。
  - **实机 `COM4 venus-test` 遥测**：`VENUS_TEST cycles=0/10 last=-110 irq=4 smmu=0 t=0x0 c=7/12 m=812/812 st=0x3 sfr=QC_IMAGE_VERSION_STRING=VIDEO.VPU.1.0-00099-PROD`。
  - 证实固件身份为 **`VIDEO.VPU.1.0-00099-PROD`**，`CMD` 已消费 `SYS_INIT` + `GET_PROPERTY`（7 DWORD），`MSG` 已返回 `812` DWORD（3,248 B）；待后续专项排查 `SESSION_INIT` 提交后 `st=0x3` 的 `CMD read_idx` 未推进问题（如 `rx_req` / `CPU_IC_SOFTINT_V6` 或 `VPU` 时钟投票）。
- **阶段 3（前置条件已明确，未做无依据私有钩子）**：
  - `nuwa` 的 `VtParavirt` 目标为 **iPadOS 27 (`24A446`)** 的 `VideoToolboxParavirtualizationSupport.framework`；本地磁盘未存放完整 `21H461` `dyld_shared_cache` 且 `COM4 ls` 屏蔽 `/System/Library/PrivateFrameworks`。
  - 后续步骤：先从 `21H461` IPSW 或设备提取 `VideoToolbox.framework` / `VideoToolboxParavirtualizationSupport.framework` 核实接口，再决定走纯内核 `AppleVideoToolboxParavirtualizationDriver` 或在 `macos-vm` 构建 4 KiB 签名用户态 `VTDecoder` 插件。

## 6. 关键风险与缓解

1. **SM8250-AC `videocc` 与 `vdd_mm` 票据**：严格使用 `fdt-live.dts` 实板参数（200 MHz `core`/`ahb`）。
2. **`KERNEL_ARGS` 1000 B 上限**：目前 `KERNEL_ARGS` 已达 `999/1000 B`；测试 `enuma-venus=1` 仅在临时 `out/boot-venus-*.img` 重包镜像中替换可选参数（如 `armcpu-psci-idle=0`），不破坏默认镜像。
3. **默认关闭门控**：确认全链路稳定零回归前，默认镜像保持 `enuma-venus=0`。
