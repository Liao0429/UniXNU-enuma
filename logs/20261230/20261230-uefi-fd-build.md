# enuma UEFI FD build (2026-12-30)

Route (the correct one): `python3 repos/UniXNU/unixnu build firmware -D work-enuma --uefi repos/uefi-enuma --out out-fw -j 3`
under `nice -n 10 ionice -c3`, PATH with toolchain-user/bin + ~/.local/bin (python 3.12.16; system python3.10 lacks tomllib).
board.toml [firmware] drives it: config=enuma, dsc=Platforms/Xiaomi/enumaPkg/enuma.dsc,
fd=Build/enumaPkg/{target}_CLANGPDB/FV/SILICIUM_UEFI.fd, preflight=scripts/enuma_firmware_preflight.py,
defines incl. FD_BASE/FD_SIZE from Resources/Configs/enuma.toml [uefi_fd] 0x9FC00000/0x300000.
Native `build_uefi.py -d enuma` is NOT the route: it would miss UniXNU/DarwinBoot packages and board defines.

## Inputs checked (all present, nothing extracted/downloaded for vendor inputs)
- Resources/Configs/enuma.toml: uefi_fd base 0x9FC00000 size 0x300000.
- Platforms/Xiaomi/enumaPkg: enuma.dsc/.fdf/.dec, Include/{APRIORI,DXE,RAW}.inc, Library/{MemoryMapLib,ConfigurationMapLib,EnumaResetSystemLib,RamoopsLogLib}.
- Binaries/enuma: 52 vendor INF (all referenced INF exist) + RawFiles (panel XML x2, SecParti/uefipil/QcomChargerCfg, battery provisions).
- EnumaInputs: Vendor.{dsc,fdf,apriori,raw.fdf}.inc present (provenance for Include/*.inc; ENUMA_VENDOR_* defines themselves unused).
  Vendor.raw.fdf.inc `raw/Panel...` paths are not referenced by enuma.fdf; Include/RAW.inc uses correct Binaries/enuma/RawFiles/ paths.
- work-enuma/.cache/firmware/dtb/sm8250-xiaomi-enuma.dtb present (preflight DTB check).
- Common/Mu, Common/Mu_OEM_Sample present; Mu_Basecore supplied by resolver feed (mu_basecore cfb93724a06f, pinned fetch + 5 submodules) into out-fw/feeds/.
- DisplayDxe/panel XML gated off by USE_CUSTOM_DISPLAY_DRIVER=0 (SimpleFbDxe path), by design.

## Result
- preflight: `enuma preflight: vendor 输入与 FD 配置一致`
- Gic-Spurious.patch applied cleanly to feed edk2 and reverted after build (git status clean).
- EDK build: DEBUG CLANGPDB AARCH64, total 00:00:29, 159 .efi produced, no errors (2 benign HwResetSystemLib warnings).
- FVMAIN: 115 FFS, EFI_FV_TAKEN_SIZE 0x6cf030; UniXNU/DarwinBoot/UFSDxe/RamManager/DxeCore present in uncompressed FVMAIN.Fv.
- FD: repos/uefi-enuma/Build/enumaPkg/DEBUG_CLANGPDB/FV/SILICIUM_UEFI.fd
  size 3145728 bytes (0x300000, exact), _FVH at 0x28, fv_len 0x300000, 0xFF tail 1889295 bytes.
  sha256 704f28a6de1e932ef555a7eb9240d5c5ee0137f55dfd68c33a67fe725a6c3ce0
- uefi-enuma HEAD 7a1acbb; no flashing, no partition change, tablet data untouched. Stop before any line-flash.
- Note: `--dry-run` still fetched pinned feeds and built BaseTools; real build then reused them.
- Disk after: 30G free. Full sanitized log: 20261230-uefi-fd-build.log (same dir).
