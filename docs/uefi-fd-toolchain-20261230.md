# enuma UEFI FD 构建实测（2026-12-30，NAS 独立复跑）

设备：小米平板 5 Pro 5G（enuma，骁龙 870）。目标产物 `SILICIUM_UEFI.fd`，
须 0x300000 = 3,145,728 B。**未刷平板、未动分区、保 LineageOS 数据，线刷前停。**

## 结论

- FD 已产且可复跑：2026-12-30 01:56–01:57 CST 在 NAS 独立复跑两遍，
  均 EXIT=0，产物恒为 3,145,728 B。
- 不需要"新版" clang：系统 Ubuntu clang/LLD 14.0.0 四件套版本匹配即可，
  UniXNU resolver 自动链接成 CLANG_BIN 并校验 clang/LLD 主版本一致。
- 哈希不逐字节可复现：三跑 sha256 分别为
  `704f28a6…c3ce0`（01:45 首产）、`630eb6c7…5cde`（01:57 复跑1）、
  `7bd3ea57…cbe2`（01:57 复跑2）；大小恒定，FVMAIN_COMPACT 已用字节
  在 1,260,520–1,260,584 间浮动。SOURCE_DATE_EPOCH 已钉 uefi-enuma
  提交时间（7a1acbb，2026-12-29 20:38:19 +0800），仍有时间/GUID 类
  字段差异，引用产物时须带当次 sha256 全值（见日志）。

## 工具链实测

- `clang --version`：Ubuntu clang version 14.0.0-1ubuntu1.1（/usr/bin/clang，
  真身 /usr/lib/llvm-14/bin/clang）
- `lld-link --version`：Ubuntu LLD 14.0.0
- resolver（repos/UniXNU/scripts/unixnu/util.py `clang_bin()` /
  `validate_clang_bin()`）：在 work 目录 `toolchain/` 下符号链接
  clang、lld-link、llvm-lib、llvm-rc 四件套，要求 clang 与 LLD
  主版本一致，否则报错要求设 CLANG_BIN；可 `--clang-bin DIR` 或
  环境变量 CLANG_BIN 覆盖。
- CLANGPDB 定义：mu_basecore `BaseTools/Conf/tools_def.template`
  复制到 work `edk2-conf/tools_def.txt`；AARCH64 段
  `*_CLANGPDB_AARCH64_CC_PATH = DEF(CLANGPDB_AARCH64_PREFIX)clang`，
  前缀 `ENV(CLANG_BIN)`，目标 `-target aarch64-unknown-windows-msvc`，
  DEBUG 标志 `-Oz -flto -gcodeview -funwind-tables`，链接
  `/Machine:ARM64 /DEBUG:GHASH /MLLVM:-exception-model=wineh`。
- mu_basecore 位置：构建实际用 UniXNU feed 解析出的
  `out-fw/feeds/mu_basecore-8f10084c`（commit cfb9372，与
  work-enuma/unixnu.lock 中 edk2 钉版 cfb93724… 一致，Gic-Spurious
  补丁构建时 apply、结束 reverse）；uefi-enuma 子模块
  `Mu_Basecore` 同为 cfb9372。README 旧路径 `~/enuma-fw/mu_basecore`
  在本机不存在，不用 `--edk2` 也能走 resolver。
- uefi-enuma：7a1acbb，子模块 Common/Mu、Common/Mu_OEM_Sample、
  Silicium-ACPI、openssl、Mu_Basecore 已就位（Binaries 未初始化，
  厂商输入走 work-enuma/.cache/firmware，共 159 文件）。
- preflight：`enuma preflight: vendor 输入与 FD 配置一致`，RC=0。

## 构建入口与命令

入口：`repos/UniXNU/unixnu build firmware`（work-enuma 为 device 目录）。
NAS 固化脚本 `run-fw.sh`（本包 src/scripts/run-fw-enuma.sh 为脱敏版）：

```bash
cd ~/unixnu-enuma-macos
export PATH=$PWD/toolchain-user/bin:$HOME/.local/bin:$PATH
timeout 5400 nice -n 10 ionice -c3 \
  python3 repos/UniXNU/unixnu build firmware \
    -D work-enuma --uefi repos/uefi-enuma --out out-fw -j 3
```

实际 EDK build 行（日志原文）：

```
build -p Platforms/Xiaomi/enumaPkg/enuma.dsc -a AARCH64 -b DEBUG \
  -t CLANGPDB -n 3 -D FD_BASE=0x9fc00000 -D FD_SIZE=0x300000 \
  -D FD_BLOCKS=768 -D ENABLE_SECUREBOOT=0 -D DEVICE_MODEL=enuma …
```

限 CPU：nice -n 10 + ionice -c3 + -j3，保电视；单跑约 30–31 s
（550 个 .obj、182 个模块、160 个 .efi 全量重编，非增量糊弄）。

## 产物校验（复跑2，01:57:44）

- 路径：repos/uefi-enuma/Build/enumaPkg/DEBUG_CLANGPDB/FV/SILICIUM_UEFI.fd
- 大小：3,145,728 B = 0x300000 ✓
- sha256：7bd3ea577c540dd9a538d48de2877dc55f7f0996cca73472dfcaa2a6dd98cbe2
- FVMAIN 99%Full：7,143,424 total / 7,139,376 used / 4,048 free
- FVMAIN_COMPACT 40%Full：3,145,728 total / 1,260,520 used
- .efi 数：160（find 全 Build 树；首产记录 159 为 FV 口径差异）
- FD/固件二进制不进仓，仅日志与脚本入包。

## 边界

- 不刷平板、不动分区、不清数据；fastboot RAM 验证须廖大人点头后另行。
- NAS 磁盘约 30G 可用（72%）；电视负载正常，未动电视/隐私文件。
