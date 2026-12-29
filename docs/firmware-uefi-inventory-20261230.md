# enuma firmware/UEFI 输入盘点与补齐（2026-12-30，NAS 实测）

范围：`work-enuma/board.toml` `[firmware]` + `configs/enuma*_defconfig` 对 bootimg 的
firmware/UEFI 输入。限 CPU（nice/ionice）、未刷机、未动分区、未碰平板数据。
固件二进制只落 NAS 本地（`.cache/`、`Binaries/enuma/`、`rom/extracted/`），不进仓；
本包只有文档与提取脚本。

## board.toml / defconfig 要求什么

- `[firmware] config="enuma"`，`dsc="Platforms/Xiaomi/enumaPkg/enuma.dsc"`，
  `fd="Build/enumaPkg/{target}_CLANGPDB/FV/SILICIUM_UEFI.fd"`，
  `preflight=["scripts/enuma_firmware_preflight.py"]`，
  defines 含 `ENUMA_VENDOR_{DSC,DXE,APRIORI,RAW}=EnumaInputs/Vendor.*.inc`。
- packages：`{uefi}`、`{uefi}/Platforms/Xiaomi`、`{tree}/package`、
  `{tree}/drivers/DarwinBoot`、`{edk2}`（Mu_Basecore）、`{uefi}/Common/Mu`、
  `{uefi}/Common/Mu_OEM_Sample`、`{uefi}/Silicon/Qualcomm`、`{uefi}/Silicon/Silicium`。
- patches：`Resources/MuPatches/Gic-Spurious.patch`（实测可干净 apply 到 Mu_Basecore）。
- preflight 硬检查：enumaPkg 的 `enuma.{dsc,fdf,dec}`、无 `TODO REQUIRED` 占位、
  `Binaries/enuma/` 非空（厂商 DXE）、设备仓 `.cache/firmware/dtb/sm8250-xiaomi-enuma.dtb`、
  `Resources/Configs/enuma.toml` 的 `[uefi_fd] base/size` 与 MemoryMapLib.c 一致
  （实测 `0x9FC00000/0x300000`，FD 3,145,728 B）。
- defconfig（base/macOS）本身不引用固件文件；macOS 运行时固件经
  `build-gop-legacy-display.py` 等脚本从 `.cache/firmware/{gpu,bt,touch,...}` 取，
  其中 touch/audio 仍是 pipa 命名（nt36532/aw882xx），enuma 须改脚本，不能改名冒充。

## 盘点结果（补齐前 → 补齐后）

| 输入 | 补齐前 | 补齐后（实测） |
|---|---|---|
| `repos/uefi-enuma`（wh1stl3/uefi-enuma） | 整仓缺失 | 浅克隆 main `7a1acbb`，292M→含子模块 766M |
| enumaPkg dsc/fdf/dec、EnumaInputs/Vendor.*.inc、BootShim.S、Resources/Configs/enuma.toml | 缺 | 齐（随仓） |
| 子模块 Common/Mu、Mu_OEM_Sample、Mu_Basecore(cfb9372=lock 的 edk2)、Silicium-ACPI、openssl | 未初始化 | `--depth 1` 全部检出到 gitlink 固定提交 |
| `Binaries/enuma` 厂商 DXE | 空（Device-Binaries 上游无 enuma 目录） | 从官方 xbl.elf 提取 52 模块 + 11 RawFiles，见下 |
| `.cache/firmware/dtb/sm8250-xiaomi-enuma.dtb` | 缺 | vendor_boot blob0 + dtbo entry07 叠加，977,523 B，sha256 `42d36a00…f698` 与 proprietary-files.txt 一致 |
| preflight | 2 项失败（Binaries 空、DTB 缺） | **通过**（python3.12 实跑 RC=0） |
| `SILICIUM_UEFI.fd` | 无 | 仍无：输入已齐，下一步才是构建（见缺口） |

## Binaries/enuma 从哪补（官方包）

上游 Device-Binaries（gitlink `a1501e0`）只有 pipa/alioth/nabu 等 79 个设备，
没有 enuma；enuma 的厂商 DXE 本就是本地从 xbl 提取、不入库的。
本次从官方 fastboot 包 `OS1.0.3.0.TKZCNXM` 的 `xbl.elf`
（3,578,376 B，sha256 `3569db09…4c66`）提取，脚本
`scripts/extract-enuma-binaries.py`：

- 外层 FV `0x888b0` 长 `0x270000`（与 proprietary-files.txt 注记一致）→
  FV_IMAGE → GUID-defined gzip 段 → 内层 FV `0x659000`，共 147 个 FFS 文件。
- `Vendor.dsc.inc` 的 52 个模块全部命中（90 个带 UI 名的模块中），
  每模块写 `<Mod>.efi` + `<Mod>.inf`（FILE_GUID=FFS GUID，
  MODULE_TYPE 由 PE 子系统定：11=DXE_DRIVER、12=DXE_RUNTIME_DRIVER），
  45 个带 `.depex`。runtime 型：EnvDxe、ResetRuntimeDxe、SdccDxe、UFSDxe。
- `Include/RAW.inc` 的 11 个 RawFiles（9 配置 + 2 面板 XML）按 GUID/UI 名对齐提取。
- 校验：UFSDxe.efi sha256 `ffeaed46…8dc9`，与 work-enuma 文档记录一致。
- 清单（含每模块哈希）落 NAS `work-enuma/.cache/firmware/binaries-enuma-manifest.json`，不进仓。
- 注意：Binaries 是手工 sparse 克隆（只取 pipa/alioth 参考）+ 本地 enuma/，
  未注册为子模块；不要跑 `git submodule update --init Binaries` 拉全量。

## rom/ 与 firmware/ 现状

- 官方 tgz 在 `rom/`（md5 后缀 `fc06cc99cc` 与文件名一致，sha256 `ba51e350…e999`）。
  本次从 tgz 补提取 22 个固件分区镜像到 `rom/extracted/`（现 32 文件）：
  xbl/xbl_config/abl/imagefv/uefi_sec/devcfg/featenabler/hyp/aop/tz/qupv3fw/
  cmnlib/cmnlib64/km41/storsec/multi_image/apdp/spunvm/vbmeta/vbmeta_system/
  rescue/metadata。未提取 userdata/cust（大且与 UEFI 无关）。
- 与 proprietary-files.txt 对照：`abl.elf`、`imagefv.elf`、`dtbo.img`、
  `vendor_boot.img`、dtbo entry07 哈希与清单（设备读回/官方 zip）完全一致；
  其余 fastboot `.elf/.mbn` 是签名 ELF 包装，与清单里 zip 的 `.img` 哈希不同，
  不能直接套用清单哈希，引用时注明来源。
- `firmware/` 已提取运行时固件齐：btfm 4、dsp/adsp 36、dtbo 29 entries、
  non-hlos/image 875（adsp/cdsp/slpi/venus/qca6390 bdwlan 等）、touch 17、
  vendor/firmware 72（a650 gmu/sqe/zap、cs35l41、ipa 等），SHA256SUMS 1016 行。
- `.cache/firmware/` 本次补落点（159 文件/163M）：dtb/、vendor_boot_a.img、
  gpu/{a650_gmu.bin,a650_zap.elf,a650_sqe.fw}、adsp/（含 squash 生成的
  adsp.mbn 19,374,252 B，squash 脚本验证 span 37MiB 合规）、venus/、slpi/、
  wifi/qca6390/、audio/cs35l41*、stock-os1.0.3.0/extracted/（16 个分区镜像）。
  bt/ 与 touch/ 此前已在位且哈希与 firmware/ 源一致。

## 仍缺 / 下一步（未做）

1. **FD 构建**：`SILICIUM_UEFI.fd` 还没编。输入已齐，但 NAS 系统 clang/LLD 14
   太旧（CLANGPDB 需匹配的新版 clang+lld-link+llvm-lib+llvm-rc，
   toolchain-user 里只有 llvm19/20 的 lib、无 bin）。需先备工具链，
   再 `./unixnu build firmware --uefi ../uefi-enuma --edk2 ../uefi-enuma/Mu_Basecore`
   （限核、保电视），产物须恰为 0x300000 B。
2. **bootimg**：FD 出来后 `unixnu bootimg --uefi ../uefi-enuma --dtb .cache/firmware/dtb/sm8250-xiaomi-enuma.dtb`；
   macOS payload 189MiB 上限与 FD 实际大小需复测（board.toml 已注）。
3. **a650_sqe.fw 版本**：.cache/gpu 里是 vendor 版；pipa 脚本注释称 vendor SQE
   版本旧、要 linux-firmware 版。enuma 这份版本未实测，构建前须核对，不要默认可用。
4. **脚本 pipa 残留**：touch 期望 `novatek_nt36532_m82_fw_tm.bin`、audio 期望
   `aw882xx_acf.bin`，enuma 实为 NT36523 + CS35L41，须改脚本指向已落位的
   `.cache/firmware/touch/novatek_nt36523_k81_fw01.bin` 与 audio/cs35l41*。
5. **live-capture / fdt.stdout**：proprietary-files.txt 里的设备读回路径
   （`.cache/live-capture/...`、`.cache/firmware/fdt.stdout`）NAS 上仍无；
   官方包已覆盖其固件用途，live FDT 仅作 DTS 对账，需要时再从平板只读导出。
6. NAS 磁盘 91%（余约 10G），FD 构建前注意 BaseTools/Build 目录占用。
