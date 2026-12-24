# SM8250-AC Venus 视频硬解（H.264 / HEVC）离线架构调研与分阶段实施方案

> 日期：2026-12-25 | 目标设备：`enuma`（Xiaomi Pad 5 Pro 5G，SM8250-AC / kona）| 状态：离线调研完成（未上机点亮）

## 1. 本地硬件证据（来自 `.cache/firmware/fdt-live.dts`）

| 项目 | 寄存器 / 属性 | 值 |
| --- | --- | --- |
| Venus PIL / Core | `qcom,venus@aab0000` | `compatible = "qcom,pil-tz-generic"`，`reg = <0xaab0000 0x2000>` |
| TrustZone PAS ID | `qcom,pas-id` | **`0x09`** |
| 固件名 | `qcom,firmware-name` | `"venus"`（`venus.mbn` / `venus.mdt` + `.b00..`，**仅存 `.cache/` 或从 UFS LUN 4 `modem_a/b` 只读加载，严禁入库**） |
| 电源与总线 | `vdd-supply` / `msm-bus` | `vdd = <0x9b>`，`vectors = <0x3f 0x200 0 0 / 0x3f 0x200 0 0x4a380>`（~304 MB/s 初始投票） |
| 时钟域 | `qcom,videocc@abf0000` | `compatible = "qcom,videocc-kona-v2"`，`reg = <0xabf0000 0x10000>`，`vdd_mx=<0x69>`，`vdd_mm=<0x68>` |
| 关键时钟 | `clocks` / `clock-names` | `xo = <0x6a 0x0f>`、`core = <0x6a 0x05>`（200 MHz）、`ahb = <0x6a 0x00>`（200 MHz） |
| 保留内存 | `memory-region` | `<0x9c>`（需在 ADT/EFI 内存窗口确认不与 XNU/DPU/GPU 冲突） |

## 2. 固件来源与红线

- **严禁**从 `nuwa` 跨用任何固件或资产（`nuwa` 为 SM8550 Iris/VPU 2.x，与 SM8250 Venus 5.x 不兼容）。
- `enuma` 自身原厂固件来源：`D:\AndroidPhoneStuff\enuma-fastboot-extracted-20261201\enuma_images_OS1.0.3.0.TKZCNXM_13.0\images\NON-HLOS.bin`（FAT16，可离线提取 `image/venus.*` 到 `.cache/firmware/venus/`，或运行时通过 `native_ufs_part_read` 从 UFS LUN 4 `modem_a`/`modem_b` 只读加载，零增 `boot.img` 体积）。

## 3. 软件栈架构（参考 VideoToolbox Paravirt 模式，仅借鉴设计）

```text
iPadOS App (Safari / Bilibili / Photos)
  └─ VideoToolbox.framework
       └─ VtParavirt.bundle (用户态 4 KiB 签名，拦截 H.264 / HEVC decode session)
            └─ IOService: EnumaVenusAccelerator (内核驱动)
                 ├─ PAS 0x09 TzBoot (SCM auth_and_reset) + videocc 时钟/GDSC
                 ├─ ARM SMMU-500 独立 Context Bank (映射码流/DPB/NV12 IOSurface)
                 └─ HFI (Host-Firmware Interface) 共享环命令/消息队列
                      └─ 输出 NV12 / UBWC IOSurface → NativeMetal 直采 / DPU 直扫
```

## 4. 分阶段实施路线

### 阶段 0：固件提取与离线验证（0 风险，不改启动镜像）
- 从 `enuma` `NON-HLOS.bin` 提取 `venus.mdt`/`venus.b*` 至 `.cache/firmware/venus/`（确认 `.gitignore` 覆盖）。
- 解析 `fdt-live.dts` 中 `memory-region = <0x9c>`、`vdd-supply = <0x9b>`、`videocc` GDSC 与 Venus SMMU SID。

### 阶段 1：内核最小点亮（独立开关 `enuma-venus=1`，默认 `0`）
- 新增 `package/video/EnumaVenus.{h,cpp}`：打开 `videocc` `xo/core/ahb`、配置保留内存、经现有 SCM/PAS 接口发起 `pas_id=0x09` 鉴权与复位。
- 初始化 HFI 共享内存环，完成 `CORE_INIT` + `GET_PROPERTY` 握手，在 `COM4` 输出 `VENUS st=ok fw=<ver>`。
- 主机侧补全 `test_venus.c`（HFI 编解码包边界与状态机，ASan+UBSan）。

### 阶段 2：单帧硬解闭环（H.264 720p/1080p）
- 分配独立 SMMU CB，支持 bitstream 输入缓冲与线性 NV12 输出缓冲。
- 验证单段 Annex-B H.264 I/P 帧解码输出 CRC32 正确、零 SMMU fault、零内核 panic。

### 阶段 3：VideoToolbox Paravirt 用户态接入
- 参考 `VideoToolbox` 外部解码插件架构（独立编写并 4 KiB 签名），将 H.264/HEVC `VTDecompressionSession` 路由至 `EnumaVenusAccelerator`。
- 产出 `IOSurface` 直接供 `NativeMetal`（已修复 `IOSurfaceGetSeed()` BT.709 NV12→BGRA8 实时刷新）消费，目标降低 B 站 1080p 播放 CPU 占用与发热。

## 5. 关键风险与缓解

1. **SM8250-AC `videocc` 与 `vdd_mm` 票据**：须核对本板 `fdt-live.dts`，避免误用 865 档位导致挂死。
2. **保留内存与 `boot.img` 预算**：优先复用 `J716fFat16` 从 UFS LUN 4 只读加载 `venus.mbn`，保持 `size_mib <= 176`。
3. **默认关闭门控**：阶段 1/2 全部以 `enuma-venus=1` 开关门控，零回归不影响主力启动链。
