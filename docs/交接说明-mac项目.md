# 交接说明 — mac 项目

> **2026-12-30 · 独立分支 `codex/enuma-macos27-vm`**　请先看[虚拟机进展与证据](../tools/enuma-macos-vm/README.md)。R27 预链接通过。B60 已进入 macOS 用户空间，WindowServer 等待 Metal 设备超时，桌面仍未显示。R28 是换用 VirtualMac 驱动的另一次实验，预链接失败。以下记录保留原项目的硬件移植进度，不能用来判断这台虚拟机已进入桌面。

> 这是交接给下一个 agent / 其他协作者的说明，只交接 mac 项目。接手先读本文件，不要重复已完成工作。

## 项目目标
- 设备：小米平板5 Pro 5G（enuma, M2105K81C, 骁龙870, 8+256GB, BL已解锁）
- 目标：移植 macOS 并专门优化
- **不要 iPadOS**（廖大人已有 iPad mini 7）；**不要 Windows 线**（他明确拒绝，除非他重开）
- 移植 macOS 无 AirDrop/Handoff/指纹/FairPlay DRM

## 仓库与协作者
- 主仓：https://github.com/Liao0429/UniXNU-enuma （公开）
- 参考仓：https://github.com/Liao0429/UniXNU-pipa-macos27
- 协作者：AL-IS-01 已于 2026-12-30 接受 Write 邀请，虚拟机工作使用独立分支。
- 其他用户：Fork + Pull Request 即可，廖大人审核合并

## 已同步完成（2026-12-29）
- 主 commit：`c31d95f5f5f747557f7bd55a0ccf8b351b4710a3`
  https://github.com/Liao0429/UniXNU-enuma/commit/c31d95f5f5f747557f7bd55a0ccf8b351b4710a3
- 386 文件：board/defconfig/驱动/板级源/builder/patches/socs + 11 脱敏日志（logs/20261229/）
- 前置 commit `a8e75d4`（logs README）
- 远程 main 头已回读验证 = c31d95f，日志远程可读
- 密钥扫描干净，固件二进制不进仓
- GitHub App 授权本身正常（所有仓库+代码读写）；push 曾 403 真因：App 缺 `workflows` 权限，含 workflow 文件整包被拒

## 2026-12-29 同步计划（历史记录）

以下工作流和首跑记录对应当时的主分支。网页同步及首跑结果见下文 15:20 和 17:28 的记录。当前分支采用手动触发，默认仅做原生链接，完整预链接使用 `prelink` 选项。请勿用旧版工作流覆盖本分支。
1. **workflow 1 文件**：`.github/workflows/enuma-macos-build.yml` 本地新版（只编译内核、artifact 只传日志，114 行）在 `~/workspace/unixnu-push-20261229/src/.github/workflows/enuma-macos-build.yml`，与远程旧版不同，App 推不了。浏览器登录 Liao0429 网页编辑覆盖提交，或 AL-IS-01 接受邀请后由他 push。commit message: `ci: compile-only workflow, logs artifact only`
2. **Actions 首跑**：https://github.com/Liao0429/UniXNU-enuma/actions → “macOS UniXNU enuma Build” → Run workflow，build_userdata=false。runner 曾容量失败，间隔重试。报 run 链接和日志结果。
3. 上面两步在 2026-12-29 15:19 已派浏览器任务执行，接手先查结果，不要重复提交冲突版本。

## NAS 第 33 轮编译记录
- 13 archive 全过，参考内核链接通过
- 最终内核链接未定义符号：78 → **20**（logs/20261229/stage1-kernel33.log）
  - pipa_sleep_*/llcc/rpmh_dump 10 个：定义在 GpuProbe，需更新 Adreno650 头文件，本地两仓没有，要上游同步或 enuma 适配
  - qcom_dsi_backlight_* 2 个
  - sheng_* 显示相关 8 个
- 根因已修：builder 缺 kernelcache 未触发板级源；6 个 Qcom 源无条件编译、IPSW 解 124MB kernelcache、补触摸/BT 固件

## 硬件差异 enuma vs pipa
- 同 SoC/GPU Adreno650/WiFi QCA6390，复用软件 PAC/macOS profile/GPU/WiFi
- 面板 2560×1600 NT36523；音频 8×CS35L41；电池 8600mAh 67W
- 放弃 5G/摄像头/指纹

## 边界
- 不刷平板、不动分区；平板 LineageOS 日常刷剧不受影响，不用常亮
- 先 fastboot boot RAM 验证再谈分区；GPT 实机测量，不抄 pipa
- Data seed 需 Actions/macOS 生成；NAS 编译限 CPU 保电视
- 固件/IPSW 在 NAS `~/unixnu-enuma-macos/`，永不进仓；日志进仓前脱敏

## 关键文件
- 阶段0审计：`workspace/unixnu-enuma-macos/阶段0审计报告-enuma-macOS.md`
- push 包：`~/workspace/unixnu-push-20261229/src/`，清单 paths.txt
- NAS：`~/unixnu-enuma-macos/`，python 用 `~/.local/bin/python3.12`

## 第 33 轮交接摘录（已被后续记录更新）
项目：小米平板5 Pro 5G（enuma，骁龙870）移植 macOS，仓库 https://github.com/Liao0429/UniXNU-enuma ，最新 commit c31d95f（386 文件含脱敏日志）。
现状：kernel 13 archive 全过，最终链接剩 20 未定义符号（睡眠/LLCC 10、背光 2、显示 8）。
待办：workflow 文件网页覆盖提交 + Actions 首跑只编译；符号逐组消，每轮报实测数字。

## 2026-12-29 15:20 更新
- workflow 已网页覆盖提交 main，commit `7fe9b00`
- Actions 首跑已触发：https://github.com/Liao0429/UniXNU-enuma/actions/runs/52471420736 （#3，build_userdata=false，触发时 Queued）
- 接手查 run 结果，容量失败重试；成功后看 kernel 日志符号数

## 2026-12-29 16:56 更新：符号清零，内核链接通过
- 原 20 未定义全消；逐层露出并消掉 25+28+3，重复符号 1 个改 weak
- kernel40：13 archive 全过，mach.development.bcm2837 21,597,520 B 链接成功
- 下一卡点：prelink 后 IPSW pin 不匹配（board.toml ipsw=iPadOS 17.7.11，pin=macOS kernelcache）
- 改动：work-enuma/scripts/build-gop-legacy-display.py 弱桩 + package/PipaPlatformSleep.cpp panel_off weak
- push 包：~/workspace/unixnu-push-20261229b/（2 文件+5 脱敏日志，workflow 不在包内）
- 构建命令固化 NAS ~/unixnu-enuma-macos/run-kernel.sh（nice10/ionice/j3，电视负载正常）
- 弱桩过渡，真实现待：GpuProbe 固件（SQE 需 linux-firmware v0x112）、EnumaDpuSmmu/EnumaBacklight 入 mac 清单、ath11k 真栈

## 2026-12-29 17:28 更新：prelink 进展 + 数据保护
- 符号清零包已推 commit `1232dfc`（2 改动+kernel36-40 日志）
- Actions 首跑 run 52471420736 失败：runner 容量 Internal server error，未真编译，需重试
- prelink IPSW pin 已修：board.toml 新增 macOS override ipsw 表；kernel41 pin 通过，配对 3430 functions/287 data/139 unpaired/0 conflicts，下一卡点 `Chained fixup imports are not supported`
- kernel42 skip-prelink native-only 成功 PRELINK_RC=0，kernel.macho sha256 fdca0b68...
- 廖大人指令：全程自主推进，线刷前叫他；**保住现在 LineageOS 数据，不想重装，不分区不清数据，他不点头不动**
- 专调估时：能刷验证 2-4 天，轻日用 2-4 周，完全日用 1-2 个月（估时非承诺）
- 当时 GitHub App 缺少 workflows 权限，协作者邀请仍待接受。2026-12-30 已接受邀请，独立分支的进度见文首。
