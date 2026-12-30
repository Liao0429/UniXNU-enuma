# enuma · macOS 27.3 虚拟机交接

2026-12-30，系统版本 `26C5035r`，设备目标为小米平板 5 Pro 5G（enuma）。**R27 完整链接和预链接通过。B60 进入 macOS 用户空间，图形桌面没有显示。R28 的虚拟显卡实验未通过预链接。**

本分支基于 [68fdec6](https://github.com/Liao0429/UniXNU-enuma/commit/68fdec61d93f3c18216e10206554db811c211d1d)。下列 R24 至 R28 实验使用 [a10e682](https://github.com/Liao0429/UniXNU-enuma/commit/a10e682b8b2223d50f7be4680eebff920661e455) 及当时的本地修订，虚拟机另有专用适配。原始板级补丁的 SHA-256 为 `dff1dd6dfd457d379204f1ea0ab459a23982ed9c3e2562e272de3508c63293aa`。整合时保留了上游的 EnumaDpuSmmu 和 EnumaFrameTrace，并让固定依赖构建继续检查实际驱动提供者。整合后的代码尚未重做整套编译和启动测试。

## 怎样核查进展

在仓库根目录运行以下命令即可读取随分支提交的脱敏记录，无需虚拟机或固件。脚本用 Python 3.11 及以上版本，须启用断言。

```sh
python3 -B tools/enuma-macos-vm/verify-snapshot.py
```

| 阶段 | 实测结果 | 记录 |
| --- | --- | --- |
| R24 | 完整链接及预链接通过。匹配到 35 个要求的强定义 | [链接](../../logs/20261230/enuma-vm/r24/link.json) · [预链接](../../logs/20261230/enuma-vm/r24/prelink-audit.json) |
| R25–R27 | 调整虚拟磁盘只读验证表后解决 R25 段重叠，R27 接入虚拟键鼠。原生未定义符号、未解析预链接引用、预链接占位函数和两处 chained imports 均为 0。第 41 轮的错误在这组输入下未复现 | [R27 链接](../../logs/20261230/enuma-vm/r27/link.json) · [预链接](../../logs/20261230/enuma-vm/r27/prelink-audit.json) · [加载器](../../logs/20261230/enuma-vm/r27/loader.json) |
| R27 驱动 | 83 个 Mach-O 条目，91 个闭包成员，61 个指定强定义核对通过。此项只覆盖清单中的符号 | [驱动提供者](../../logs/20261230/enuma-vm/r27/providers.json) · [依赖修订](../../logs/20261230/enuma-vm/r27/revisions.json) |
| B54–B59 | 对照了只读系统盘的 EROFS、独立 APFS Data、挂载检查和平台 UUID 等待。Data 模板核对 9,722 项。真实键鼠事件可到达虚拟 HID 驱动 | [实验工具](work/vm/desktop/) |
| B60 | `loginwindow`、`hidd`、`WindowServer` 已执行。连续采集 438 次、224,436 字节，无游标断点。三个只读系统盘写入均为 0，Data 后端累计写入 653,602,816 字节 | [进程及故障摘录](../../logs/20261230/enuma-vm/b60/processes.log) · [计数及截图哈希](../../logs/20261230/enuma-vm/b60/summary.json) |
| R28 | 相同版本的 VirtualMac2,1 复用三份系统卷。另取 23,308,096 字节的虚拟机专用 kernelcache，核对 ZIP CRC 及清单摘要。Linux 端能枚举 llvmpipe，主机库编译通过。来宾端预链接失败，未引导 | [输入](../../logs/20261230/enuma-vm/r28/virtual-graphics.json) · [主机和返回码](../../logs/20261230/enuma-vm/r28/host.json) · [预链接报错](../../logs/20261230/enuma-vm/r28/prelink.log) |

### 当前卡点

**B60 的桌面没有首帧。** 统一日志中的 `No suitable Metal devices present after 30 seconds.` 已通过目录记录匹配到 PID 105 的 WindowServer。另一次记录属于诊断进程 PID 204。内核共记录 6 次 WindowServer 因 SIGABRT 退出。末次采样有 20 个输入事件、8 个 HID 报告，帧提交及交换计数仍为 0。QEMU 测量已结束，测试程序返回 4。启动画面、进程启动和输入计数都不足以证明可以操作桌面。

**R28 的驱动地址不匹配。** 复用 R27 原生对象切换到 `kernelcache.release.vma2` 时，95 个闭包成员已选出。预链接器报告 `IOHIDDevice::handleOpen` 的原始目标超出了保留的可执行代码范围。匹配器行里的 48 个未配对目标是配对统计，不能当成最终未定义符号数。该轮没有生成可验收的内核，Linux 的 Vulkan 枚举和库编译也没有验证来宾 Metal 渲染。

后续如恢复实验，先在隔离目录用匹配的虚拟机输入重新生成并验证驱动绑定，保持平板配置独立。通过预链接、加载器和实际显示传输检查后，再以真实桌面截图及可见的操作响应验收。本次未操作平板、分区或 NAS。

## 代码与使用条件

- [内核构建入口](../../scripts/enuma_macos.py) 与 [依赖清单](../../scripts/enuma_macos_deps.py) 用于设备源码。构建根目录和每次的新日志目录必须位于仓库外。[工作流](../../.github/workflows/enuma-macos-build.yml) 为手动触发，默认只做原生链接，选择 `prelink` 后执行完整预链接。工作流只上传日志，本次分支交接未派发它。
- [前期核验脚本](outputs-prelink/tools/) 保存了 Mach-O 审计、编译器 ABI 检查与早期启动观察工具。[虚拟机目录](work/vm/desktop/) 包含后续介质校验、可写 Data、GOP、HID、显示采集、交互窗口和故障诊断工具。它们依赖独立的 Ubuntu 构建机、交叉工具链和项目专用目录。仓库不提供即用虚拟机或系统镜像。
- [session.py](work/vm/desktop/session.py) 对应 B60 的 R27 实验配置。它依赖 `/home/ubuntu/lab` 及记录中的 R27 哈希，缺省只检查已有输入。Windows 端 [Open-Enuma.cmd](work/vm/desktop/Open-Enuma.cmd) 依赖本地 QEMU、仅回环的 SSH 端口和该机自己的主机指纹及密钥。运行文件应放在独立的本地工作区外层副本中，切勿把输入或凭据加入 Git。
- [trace_chunks.py](work/vm/desktop/trace_chunks.py) 和 [crash-summary.py](work/vm/desktop/crash-summary.py) 用于解析测试系统的公开诊断事件。压缩解码器以 [Sootmark 的公开样本](https://github.com/Sootmark/unifiedlog/tree/94edc049177f433de621d509c54d3e0131ce17a9) 做交叉核验。
- [pvg-host-build.sh](work/vm/desktop/pvg-host-build.sh) 仅用于历史主机端实验。它核对 [Reims 提交](https://github.com/steelbrain/reims-vgpu/tree/4736dda39cd85b3af676217b0e52bc2e9bba8149) 与 [metal2vulkan 提交](https://github.com/steelbrain/metal2vulkan/tree/fa07d59e81580a8f1378077a1f2e38da0cc90b9a)。[虚拟机预链接工具](work/vm/desktop/pvg-prelink.py) 对应 R28 失败现场，保留了失败检查。

## 日志边界

[公开校验清单](../../logs/20261230/enuma-vm/SHA256SUMS.txt) 只覆盖本分支中的文字记录。R24/R27 的 JSON 来自原始核验文件，B60 与 R28 摘录只保留定位所需字段。设备专属标识、密钥、固件、系统卷、内核、镜像及运行目录均未加入本分支。

[本地归档索引](../../logs/20261230/enuma-vm/local-archive-index.json) 列出九份启动与构建证据包及另存的 R28 日志包。前九包共 5,690 条记录，含 262 张原始截图。完整归档保存在实验机。持有这些归档时可用 [verify-evidence.py](outputs-desktop/verify-evidence.py) 对前九包做逐项核对，R28 包另有独立的 SHA-256 清单。
