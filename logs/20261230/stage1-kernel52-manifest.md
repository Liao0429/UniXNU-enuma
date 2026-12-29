# kernel52 清单：DTB 再生 + gpu_addon/boot_shims 双关 payload（2026-12-30）

任务 A 实测，NAS `~/unixnu-enuma-macos/`，全程 `nice -n 10 ionice -c3`、payload `-j 3`。
未刷机、未动分区、未碰 LineageOS 数据；线刷前停。

## 1. DTB 再生 — 成功，与 01:22 产物逐字节一致

- 输入恢复：`rom/extracted/` 原只有 5 个 elf（abl/imagefv/uefi_sec/xbl_config/xbl），
  从 `rom/enuma_images_OS1.0.3.0.TKZCNXM_20240508.0000.00_13.0_cn_fc06cc99cc.tgz`
  只读提取单个成员 `enuma_images_OS1.0.3.0.TKZCNXM_13.0/images/vendor_boot.img`
  （`tar -xzf ... -O <member>`，约 49s）；tgz 未改动
  （5,411,798,301 B，mtime 2026-12-29 03:32:56 +0800，提取前后一致）。
- `rom/extracted/vendor_boot.img`：100,663,296 B（96 MiB），
  sha256 `3da202d0c9a5b618b61cd1923e87810536c5f70c9da7875de80075290641daba`，
  头 `VNDRBOOT` version 3。
- 实跑：`nice -n 10 ionice -c3 ~/.local/bin/python3.12 make-enuma-dtb.py .`，RC=0。
  - vendor_boot dtb_size 1,613,832；blob0 540,195 B，
    sha256 `324049d746aaa16ada3b425ea5eed30f6d49a90c9d63d5e57ea5a632c27becb8`
  - `firmware/dtbo/entry07.dtbo` 497,805 B，
    sha256 `ba188a895780a100fa8be3bb9622b0b5d8e1a4b6ad3821260476029251c6362f`
- 输出 `work-enuma/.cache/firmware/dtb/sm8250-xiaomi-enuma.dtb`：
  - 977,523 B，sha256 `42d36a005024e1a7c55cb5da077a13bb17e9fb9a79dc9dfac8a61cf1e182f698`
  - magic `0xd00dfeed`，totalsize 977,523（=文件大小），version 17，
    off_dt_struct 56，off_dt_strings 898,452，size_dt_struct 898,396，
    size_dt_strings 79,071
  - `cmp` 与再生前 01:22 产物（备份 `logs/dtb-before-20261230-0142.dtb`）：
    IDENTICAL
  - `fdtget / model` = `Qualcomm Technologies, Inc. kona v2.1 SoC`（RC=0）
  - `fdtget / compatible` = `qcom,kona`（RC=0）
  - 注意（实测，不粉饰）：根 model/compatible 是 kona 通用值，不是 enuma 专名；
    fdtdump 头部 qcom,board-id = <0 0>。entry07 overlay 已应用（产物大小/hash
    与此前一致），但板级身份字段仍是通用值，后续 ADT/DTB 身份需另行核。

## 2. board.toml 双关 — 已改并留 NAS

- 文件：`work-enuma/board.toml`，macOS override
  `[os_overrides."macos-27.3-26C5035r".payload.runtime]`
  （任务所述 [payload.runtime] 在此文件里是该 override 表）。
- 备份：`work-enuma/board.toml.bak-20261230-doubleoff`
  （19,501 B，sha256 `4ed846d96dab57c19958f4aac05cc2b005f638528711b9745862ef6edee9aea8`，
  与改前原件一致）。
- 改动（附降级验证注释，见同目录 diff）：
  `gpu_addon = true -> false`（第 410 行）、`boot_shims = true -> false`（第 426 行）。
  tomllib 解析校验：`False False`。
- 这是降级验证开关，不是可启动 GPU 声明；SDK/plugin 路线修好后须恢复 true。

## 3. payload 双关实跑 — 越过 GPU plugin，新卡点 unique-chip-id，无 payload.img

- 脚本留 NAS：`run-payload-doubleoff.sh`（run-payload.sh 类命令，
  timeout 7200、`nice -n 10 ionice -c3`、`-j 3`，env 同 run-payload-resume.sh）。
- 日志：NAS `logs/stage1-kernel52-payload-doubleoff.log`（2,424 B 原件；
  脱敏副本同目录，2,353 B）。
- 时序：2026-12-30T01:44:30+08:00 起，01:44:39 结束（约 9s），
  `PAYLOAD_DOUBLEOFF_RC=1`。
- 越过 GPU 卡点证据：日志无 build-native-metal-plugin/mesa/gpuaddon/boot-shims
  字样（grep 计数 0）；`build-boot-runtime.py` 正常返回，
  `== runtime: ... preserved seed sha256 5656a469...` 后进入 `== payload`。
  对照 kernel51：卡在 mesa configure
  `Unable to detect linker ... -isysroot macosx` / build-native-metal-plugin RC=1。
- runtime 产物（`out-stage1/enuma/macos-27.3-26C5035r/enuma_macos/runtime/`）：
  - `request.json` 1,308 B：`gpu_addon_enabled=false`、`boot_shims=false`、
    `gpu_backend=null`、`gpu_addon=null`
  - `generated.json` 267 B：`gpu_addon=null`
  - `owner-trust.bundle` 451,264 B，
    sha256 `002db2e6ee9000c891bad43247bfa9c55ad6d3b2ee62e6c0b9e1965e78926da6`
  - `inputs.json` 542 B；`data.dbr` 139,376 B（2026-12-29 既有 seed，未再生），
    sha256 `5656a4695382a2f9e86cc4a054ab6a99af76ece85e60e983a76c19daa43b5f24`
- 新卡点原文：
  `unixnu: the platform seed is not stored in any repository: pass --unique-chip-id HEX (or UNIXNU_UNIQUE_CHIP_ID)`
- `payload/` 目录只有 `.build-pending`（43 B，
  "The latest payload build has not completed"）；`find out-stage1/enuma -iname "*.img"`
  无结果 —— **没有产出 payload.img**，不假装。
- 未自行生成 unique-chip-id：`work-enuma/docs/llm-build-and-flash.md` 要求
  8-hex 随机值作仓库 secret、不用真实 ECID；这是持久平台身份/secret 决策，
  本任务未授权生成或落盘，需廖大人/主 agent 定值与存放（NAS 本地 env 600 或
  GitHub secret）后再跑同一命令。

## 4. 本目录脱敏副本

- `stage1-kernel52-dtb-regen.log`（3,936 B）
- `stage1-kernel52-payload-doubleoff.log`（2,353 B，home 路径 -> `~`，Data UUID 已打码）
- `stage1-kernel52-board-doubleoff.diff`（1,271 B）
- `stage1-kernel52-manifest.md`（本清单）
