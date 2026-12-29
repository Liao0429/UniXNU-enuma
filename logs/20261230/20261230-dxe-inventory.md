# enuma xbl/abl DXE inventory (2026-12-30)

Read-only parse of rom/extracted images; no flashing/partition change. Stdlib parser `20261230-parse-dxe.py` (pip uefi-firmware-parser: no distribution available from NAS pip index, so not used). Qualcomm GZIP_QC + LZMA GUID sections decompressed recursively; version-section name at +4.

## Images

| image | size | sha256 | ELF | entry | _FVH |
|---|---:|---|---|---|---|
| rom/extracted/xbl.elf | 3578376 | `3569db098a36e034e8b1f1df1aa868d764909cad0147d7c3e17234a6cab84c66` | 64-bit machine 0xb7 | 0x148157a8 | 0x888d8 |
| rom/extracted/xbl_config.elf | 102288 | `a23fdf0529e5735e3f90a99552964f8dbc3b80265053f333b54e6782c6892546` | 64-bit machine 0x28 | 0x148d0000 | none |
| rom/extracted/abl.elf | 208896 | `5681238f451a98e68daf211e16394b781a6d324197078d7ba8fc7c8375587b4a` | 32-bit machine 0x28 | 0x9fa00000 | 0x3028 |
| rom/extracted/imagefv.elf | 2097152 | `08f3c2e41ff830468fb8aea5a2edbbde060a963e14252e09a2a2384d4a28f447` | 32-bit machine 0x28 | 0x0 | 0x3028 |
| rom/extracted/uefi_sec.mbn | 124918 | `0365d4c2798a0c87ef3993614640ac499e50a2cb2cafc0defe27deaac947137d` | 32-bit machine 0x28 | 0x0 | none |

## Firmware volumes

| context | offset | length | header | fs_guid | erased_tail |
|---|---:|---:|---:|---|---:|
| xbl.elf | 0x888b0 | 2555904 | 72 | 8c8ce578-8a3d-4f1c-9935-896185c32dd3 | 4488 |
| xbl.elf/9e21fd93-9c72-4c15-8c4b-e77f1db2d792[GZIP_QC] | 0x8 | 6656000 | 72 | 8c8ce578-8a3d-4f1c-9935-896185c32dd3 | 560 |
| abl.elf | 0x3000 | 196608 | 72 | 8c8ce578-8a3d-4f1c-9935-896185c32dd3 | 32016 |
| abl.elf/9e21fd93-9c72-4c15-8c4b-e77f1db2d792[LZMA] | 0x8 | 946368 | 72 | 8c8ce578-8a3d-4f1c-9935-896185c32dd3 |  |
| imagefv.elf | 0x3000 | 2084864 | 72 | 8c8ce578-8a3d-4f1c-9935-896185c32dd3 | 2028312 |
| imagefv.elf/072be68a-6ec0-b209-9b83-276f017ebeaa[LZMA] | 0x8 | 729088 | 72 | 8c8ce578-8a3d-4f1c-9935-896185c32dd3 | 3216 |

## Counts (measured)

```json
{
 "xbl.elf": {
  "ffs_total": 151,
  "by_type": {
   "PAD": 2,
   "SECURITY_CORE": 1,
   "FREEFORM": 57,
   "VOLUME_IMAGE": 1,
   "DXE_CORE": 1,
   "DRIVER": 88,
   "APPLICATION": 1
  },
  "dxe_total": 90,
  "dxe_by_type": {
   "DXE_CORE": 1,
   "DRIVER": 88,
   "APPLICATION": 1
  },
  "dxe_named": 90
 },
 "xbl_config.elf": {
  "ffs_total": 0,
  "by_type": {},
  "dxe_total": 0,
  "dxe_by_type": {},
  "dxe_named": 0
 },
 "abl.elf": {
  "ffs_total": 3,
  "by_type": {
   "VOLUME_IMAGE": 1,
   "PAD": 1,
   "APPLICATION": 1
  },
  "dxe_total": 1,
  "dxe_by_type": {
   "APPLICATION": 1
  },
  "dxe_named": 1
 },
 "imagefv.elf": {
  "ffs_total": 12,
  "by_type": {
   "VOLUME_IMAGE": 1,
   "PAD": 1,
   "FREEFORM": 10
  },
  "dxe_total": 0,
  "dxe_by_type": {},
  "dxe_named": 0
 },
 "uefi_sec.mbn": {
  "ffs_total": 0,
  "by_type": {},
  "dxe_total": 0,
  "dxe_by_type": {},
  "dxe_named": 0
 },
 "ALL": {
  "ffs_total": 166,
  "dxe_total": 91,
  "apriori_count": 84,
  "apriori_resolved": 84
 }
}
```

DXE definition: FFS type DXE_CORE(0x05)/DRIVER(0x07)/COMBINED_PEIM_DRIVER(0x08)/APPLICATION(0x09)/COMBINED_MM_DXE(0x0c). Total DXE executables = 91.

## DXE drivers / applications

| # | source | name | GUID | type | FFS size | PE/TE size | offset in FV |
|---:|---|---|---|---|---:|---:|---|
| 1 | xbl.elf | DxeCore | `d6a2cb7f-6a18-4e2f-b43b-9920a733700a` | DXE_CORE | 172080 | 172032 | 0x5e0 |
| 2 | xbl.elf | ArmCpuDxe | `b8d9777e-d72a-451f-9bdb-bafb52a68415` | DRIVER | 53308 | 53248 | 0x2a610 |
| 3 | xbl.elf | RuntimeDxe | `b601f8c4-43b7-4784-95b1-f4226cb40cee` | DRIVER | 36926 | 36864 | 0x37650 |
| 4 | xbl.elf | SecurityStubDxe | `f80697e9-7fd6-4665-8646-88e33ef71dfc` | DRIVER | 53320 | 53248 | 0x40690 |
| 5 | xbl.elf | SecRSADxe | `32c71e68-83a8-46ed-aed1-094e71b12057` | DRIVER | 41012 | 40960 | 0x4d6d8 |
| 6 | xbl.elf | ASN1X509Dxe | `c2f9a4f5-f7b4-43e7-ba99-5ea804cc103a` | DRIVER | 41016 | 40960 | 0x57710 |
| 7 | xbl.elf | VerifiedBootDxe | `a25f5839-4d55-428f-8f0b-5ce1d565f53e` | DRIVER | 61512 | 61440 | 0x61748 |
| 8 | xbl.elf | MiTokenDxe | `068aae46-bdc6-4073-85d5-31c5eef19a15` | DRIVER | 41022 | 40960 | 0x70790 |
| 9 | xbl.elf | ScmDxe | `2d7a83e3-e343-4ffb-9109-631f2ee11694` | DRIVER | 49222 | 49152 | 0x7a7d0 |
| 10 | xbl.elf | TzDxe | `6925fad3-e243-4b69-ad61-3f978c8abc60` | DRIVER | 61508 | 61440 | 0x86818 |
| 11 | xbl.elf | WatchdogTimer | `f099d67f-71ae-4c36-b2a3-dceb0eb2b7d8` | DRIVER | 32852 | 32768 | 0x95860 |
| 12 | xbl.elf | CapsuleRuntimeDxe | `42857f0a-13f2-4b21-8a23-53d3f714b840` | DRIVER | 32860 | 32768 | 0x9d8b8 |
| 13 | xbl.elf | RscRtDxe | `d93ce3d8-a7eb-4730-8c8e-cc466a9ecc3c` | DRIVER | 41018 | 40960 | 0xa5918 |
| 14 | xbl.elf | SCHandlerRtDxe | `6c2004ef-4e0e-4be4-b14c-340eb4aa5891` | DRIVER | 32854 | 32768 | 0xaf958 |
| 15 | xbl.elf | VariableDxe | `2b0ecdce-01ae-446e-9ffd-c4217de0340f` | DRIVER | 49216 | 49152 | 0xb79b0 |
| 16 | xbl.elf | EmbeddedMonotonicCounter | `37795ba0-e1cf-4ed5-bd8b-16df6bcb1e1a` | DRIVER | 32858 | 32768 | 0xc39f0 |
| 17 | xbl.elf | SimpleTextInOutSerial | `857a8741-0eec-43bd-9482-27d14ed47d72` | DRIVER | 32852 | 32768 | 0xcba50 |
| 18 | xbl.elf | ResetRuntimeDxe | `3ae17db7-3cc5-4b89-9304-9549211057ef` | DRIVER | 41048 | 40960 | 0xd3aa8 |
| 19 | xbl.elf | RealTimeClock | `b336f62d-4135-4a55-ae4e-4971bbf0885d` | DRIVER | 36932 | 36864 | 0xddb00 |
| 20 | xbl.elf | MetronomeDxe | `4c6e0267-c77d-410d-8100-1495911a989d` | DRIVER | 28738 | 28672 | 0xe6b48 |
| 21 | xbl.elf | PrintDxe | `79e4a61c-ed73-4312-94fe-e3e7563362a9` | DRIVER | 32826 | 32768 | 0xedb90 |
| 22 | xbl.elf | DevicePathDxe | `9b680fce-ad6b-4f3a-b60b-f59899003443` | DRIVER | 73796 | 73728 | 0xf5bd0 |
| 23 | xbl.elf | ConPlatformDxe | `51ccf399-4fdf-4e55-a45b-e123f84d456a` | DRIVER | 41022 | 40960 | 0x107c18 |
| 24 | xbl.elf | ConSplitterDxe | `408edcec-cf6d-477c-a5a8-b4844e3de281` | DRIVER | 57406 | 57344 | 0x111c58 |
| 25 | xbl.elf | GraphicsConsoleDxe | `cccb0c28-4b24-11d5-9a5a-0090273fc14d` | DRIVER | 49222 | 49152 | 0x11fc98 |
| 26 | xbl.elf | HiiDatabase | `348c4d62-bfbd-4882-9ece-c80bb1c4783b` | DRIVER | 143424 | 143360 | 0x12bce0 |
| 27 | xbl.elf | FontDxe | `ed15ffd5-bc96-4107-9118-95366600188e` | DRIVER | 41068 | 40960 | 0x14ed20 |
| 28 | xbl.elf | EnvDxe | `90a49afd-422f-08ae-9611-e788d3804845` | DRIVER | 65590 | 65536 | 0x158d90 |
| 29 | xbl.elf | QcomWDogDxe | `040e1e61-0afb-411b-9ec9-00f3fc59cc13` | DRIVER | 32832 | 32768 | 0x168dc8 |
| 30 | xbl.elf | ArmGicDxe | `de371f7c-dec4-4d21-adf1-593abcc15882` | DRIVER | 36940 | 36864 | 0x170e08 |
| 31 | xbl.elf | ArmTimerDxe | `49ea041e-6752-42ca-b0b1-7344fe2546b7` | DRIVER | 32848 | 32768 | 0x179e58 |
| 32 | xbl.elf | ChipInfo | `10e193df-9966-44e7-b17c-59dd831e20fc` | DRIVER | 45146 | 45056 | 0x181ea8 |
| 33 | xbl.elf | SmemDxe | `f541d663-4a48-40aa-aabf-ff158ccae34c` | DRIVER | 41016 | 40960 | 0x18cf08 |
| 34 | xbl.elf | ULogDxe | `e43128a8-8692-42b6-8afa-676158578d18` | DRIVER | 77880 | 77824 | 0x196f40 |
| 35 | xbl.elf | NpaDxe | `cb29f4d1-7f37-4692-a416-93e82e219711` | DRIVER | 81974 | 81920 | 0x1a9f78 |
| 36 | xbl.elf | CmdDbDxe | `aba01ff8-2ccb-4e12-8b2e-cd3f4a742993` | DRIVER | 32826 | 32768 | 0x1bdfb0 |
| 37 | xbl.elf | PwrUtilsDxe | `0401b830-bff9-44a2-a5f6-95734a33c017` | DRIVER | 32832 | 32768 | 0x1c5ff0 |
| 38 | xbl.elf | RpmhDxe | `cb29f4d1-7f37-4692-a416-93e82e219766` | DRIVER | 65608 | 65536 | 0x1ce030 |
| 39 | xbl.elf | CPRDxe | `1b52138d-3fa3-4e50-b958-20887353f809` | DRIVER | 65606 | 65536 | 0x1de078 |
| 40 | xbl.elf | PdcDxe | `b43c22db-6333-490c-872d-0a73439059fd` | DRIVER | 32822 | 32768 | 0x1ee0c0 |
| 41 | xbl.elf | DiskIoDxe | `6b38f7b4-ad98-40e9-9093-aca2b5a253c4` | DRIVER | 45108 | 45056 | 0x1f60f8 |
| 42 | xbl.elf | PartitionDxe | `1fa1f39e-feff-4aae-bd7b-38a070a3b609` | DRIVER | 49210 | 49152 | 0x201130 |
| 43 | xbl.elf | Fat | `961578fe-b6b7-44c3-af35-6bc705cd2b1f` | DRIVER | 65576 | 65536 | 0x20d170 |
| 44 | xbl.elf | EnglishDxe | `cd3bafb6-50fb-4fe8-8e4e-ab74d2c1a600` | DRIVER | 32822 | 32768 | 0x21d198 |
| 45 | xbl.elf | FvSimpleFileSystem | `907125c0-a5f1-11e3-a3fe-a3198b49350c` | DRIVER | 45126 | 45056 | 0x2251d0 |
| 46 | xbl.elf | DALSys | `8e9bd160-b184-11df-94e2-0800200c9a66` | DRIVER | 344134 | 344064 | 0x230218 |
| 47 | xbl.elf | ClockDxe | `4db5dea6-5302-4d1a-8a82-677a683b0d29` | DRIVER | 217178 | 217088 | 0x284260 |
| 48 | xbl.elf | VcsDxe | `8bd3b475-401a-4b0b-9315-edee61a1eae5` | DRIVER | 49238 | 49152 | 0x2b92c0 |
| 49 | xbl.elf | HALIOMMU | `9a00771f-36d4-4dd5-8916-c48ed9b16b86` | DRIVER | 45326 | 45056 | 0x2c5318 |
| 50 | xbl.elf | HWIODxeDriver | `af9763a2-033b-4109-8e17-56a98d380c92` | DRIVER | 36948 | 36864 | 0x2d0428 |
| 51 | xbl.elf | GpiDxe | `569ea0de-b557-4043-84cf-01103fe516e5` | DRIVER | 86282 | 86016 | 0x2d9480 |
| 52 | xbl.elf | I2C | `04de8591-d2b3-4077-bbbe-b12070094eb6` | DRIVER | 41076 | 40960 | 0x2ee590 |
| 53 | xbl.elf | SPI | `7a32bd23-f735-4f57-aa1a-447d2fe3be0d` | DRIVER | 41076 | 40960 | 0x2f8608 |
| 54 | xbl.elf | SPMI | `2a7b4bef-80cd-49e1-b473-374ba4d673fc` | DRIVER | 45106 | 45056 | 0x302680 |
| 55 | xbl.elf | SdccDxe | `f10f76db-42c1-533f-34a8-69be24653110` | DRIVER | 110680 | 110592 | 0x30d6b8 |
| 56 | xbl.elf | UFSDxe | `0d35cd8e-97ea-4f9a-96af-0f0d89f76567` | DRIVER | 118870 | 118784 | 0x328710 |
| 57 | xbl.elf | DALTLMM | `8681cc5a-0df6-441e-b4b8-e915c538f067` | DRIVER | 36936 | 36864 | 0x345768 |
| 58 | xbl.elf | FeatureEnablerDxe | `1c04f529-0612-4319-9315-b2e75c16810a` | DRIVER | 32836 | 32768 | 0x34e7b0 |
| 59 | xbl.elf | VibratorDxe | `82c22dec-6375-4a61-aae1-573b137a3dec` | DRIVER | 61572 | 61440 | 0x3567f8 |
| 60 | xbl.elf | DisplayDxe | `4138022f-06c7-4f79-9c94-7e33b511a4e7` | DRIVER | 315614 | 315392 | 0x365880 |
| 61 | xbl.elf | PlatformInfoDxeDriver | `b105211b-bbbd-4add-a3b0-d1cf4a52154c` | DRIVER | 36964 | 36864 | 0x3b2960 |
| 62 | xbl.elf | ButtonsDxe | `5bd181db-0487-4f1a-ae73-820e165611b3` | DRIVER | 41090 | 40960 | 0x3bb9c8 |
| 63 | xbl.elf | PmicDxe | `5776232e-082d-4b75-9a0e-fe1d13f7a5d9` | DRIVER | 192600 | 192512 | 0x3c5a50 |
| 64 | xbl.elf | ChargerExDxe | `2e3042f3-2bb9-463f-8866-56d75b7c4ab0` | DRIVER | 32834 | 32768 | 0x3f4aa8 |
| 65 | xbl.elf | QcomChargerDxeLA | `4bce7f36-428e-4393-99e3-7e0844404dba` | DRIVER | 139338 | 139264 | 0x3fcaf0 |
| 66 | xbl.elf | UsbPwrCtrlDxe | `11faed4c-b21f-4d88-8e48-c4c28a1e50df` | DRIVER | 36932 | 36864 | 0x41eb40 |
| 67 | xbl.elf | AdcDxe | `5a5cb8ca-9382-4e0c-b383-77fb517cd9eb` | DRIVER | 41046 | 40960 | 0x427b88 |
| 68 | xbl.elf | TsensDxe | `f09ad92e-485c-9cdb-3e05-3385c38f94cc` | DRIVER | 32842 | 32768 | 0x431be0 |
| 69 | xbl.elf | LimitsDxe | `f09ad92e-4e91-490f-ab99-e69939b840b2` | DRIVER | 69684 | 69632 | 0x439c30 |
| 70 | xbl.elf | DDRInfoDxe | `7db0793a-4402-4be1-906e-d0fabad2707e` | DRIVER | 41022 | 40960 | 0x44ac68 |
| 71 | xbl.elf | UsbfnDwc3Dxe | `94f8a6a7-dc34-4101-88c1-99179cceae83` | DRIVER | 102750 | 102400 | 0x454ca8 |
| 72 | xbl.elf | XhciPciEmulation | `beb12bee-f6e1-11e1-9fb8-6c626de4aeb1` | DRIVER | 45362 | 45056 | 0x46de08 |
| 73 | xbl.elf | XhciDxe | `b7f50e91-a759-412c-ade4-dcd03e7f7c28` | DRIVER | 94256 | 94208 | 0x478f40 |
| 74 | xbl.elf | UsbBusDxe | `240612b7-a063-11d4-9a3a-0090273fc14d` | DRIVER | 77876 | 77824 | 0x48ff70 |
| 75 | xbl.elf | UsbKbDxe | `2d2e62cf-9ecf-43b7-8219-94e7fc713dfe` | DRIVER | 53298 | 53248 | 0x4a2fa8 |
| 76 | xbl.elf | UsbMassStorageDxe | `9fb4b4a7-42c0-4bcd-8540-9bcc6711f83e` | DRIVER | 49220 | 49152 | 0x4affe0 |
| 77 | xbl.elf | UsbMsdDxe | `5af77f10-90df-4e7e-8325-a17ec09d5443` | DRIVER | 53308 | 53248 | 0x4bc028 |
| 78 | xbl.elf | UsbDeviceDxe | `3299a266-15f0-4346-8318-716336736d3e` | DRIVER | 49218 | 49152 | 0x4c9068 |
| 79 | xbl.elf | UsbConfigDxe | `cd823a4d-7dec-4531-ae5d-4134fa4127b8` | DRIVER | 94342 | 94208 | 0x4d50b0 |
| 80 | xbl.elf | UsbInitDxe | `0a134f0e-075e-40b3-9c63-3b3906804663` | DRIVER | 32846 | 32768 | 0x4ec138 |
| 81 | xbl.elf | HashDxe | `3adf8dda-1850-44c5-8c63-bb991849bc6f` | DRIVER | 102448 | 102400 | 0x4f4188 |
| 82 | xbl.elf | CipherDxe | `5f0937cd-73f9-445e-b320-bb6fd5d3cbde` | DRIVER | 98356 | 98304 | 0x50d1b8 |
| 83 | xbl.elf | MacDxe | `20583a66-3c26-4d9e-9a8c-e2dfa2914015` | DRIVER | 98350 | 98304 | 0x5251f0 |
| 84 | xbl.elf | RngDxe | `b0d3689e-11f8-43c6-8ece-023a29cec35b` | DRIVER | 32814 | 32768 | 0x53d220 |
| 85 | xbl.elf | QcomBds | `5a50aa81-c3ae-4608-a0e3-41a2e69baf94` | DRIVER | 106552 | 106496 | 0x545250 |
| 86 | xbl.elf | PILDxe | `1d317734-4083-47c6-83ea-e3a42f2a6bff` | DRIVER | 110662 | 110592 | 0x55f288 |
| 87 | xbl.elf | PILProxyDxe | `8cf9c920-d5e6-4dac-bef9-6e6a4eec7add` | DRIVER | 36960 | 36864 | 0x57a2d0 |
| 88 | xbl.elf | SPSSDxe | `5d787b6c-6254-43f5-a7a8-cb25329cf97e` | DRIVER | 45128 | 45056 | 0x583330 |
| 89 | xbl.elf | QcomChargerApp | `eee9c2b1-16ca-4f34-87ea-2e6d1e160cc4` | APPLICATION | 86080 | 86016 | 0x58e378 |
| 90 | xbl.elf | ShmBridgeDxe | `9c1eb71f-dd6c-4ed5-9f6a-5cc0ca789f16` | DRIVER | 36930 | 36864 | 0x5a33b8 |
| 91 | abl.elf | LinuxLoader | `f536d559-459f-48fa-8bbc-43b554ecae8d` | APPLICATION | 946232 | 946176 | 0x80 |

## Non-DXE FFS (summary)

| source | name | GUID | type | size | offset |
|---|---|---|---|---:|---|
| xbl.elf |  | `ffffffff-ffff-ffff-ffff-ffffffffffff` | PAD | 4000 | 0x888f8 |
| xbl.elf |  | `8af09f13-44c5-96ec-1437-dd899cb5ee5d` | SECURITY_CORE | 258072 | 0x89898 |
| xbl.elf | uefiplat.cfg | `dde58710-41cd-4306-dbfb-3fa90bb1d2dd` | FREEFORM | 8013 | 0xc88b0 |
| xbl.elf |  | `9e21fd93-9c72-4c15-8c4b-e77f1db2d792` | VOLUME_IMAGE | 2281252 | 0xca800 |
| xbl.elf |  | `ffffffff-ffff-ffff-ffff-ffffffffffff` | PAD | 44 | 0x50 |
| xbl.elf |  | `fc510ee7-ffdc-11d4-bd41-0080c73c8881` | FREEFORM | 1372 | 0x80 |
| xbl.elf | BDS_Menu.cfg | `a91d838e-a5fa-4138-825d-455e2303079e` | FREEFORM | 2880 | 0x5ac400 |
| xbl.elf | logo1.bmp | `a91d838e-a5fa-4138-825d-455e23030794` | FREEFORM | 9318 | 0x5acf40 |
| xbl.elf | Panel_truly_wqxga_dsc_cmd.xml | `8cae2c55-fc5a-410b-812b-8ca22f572f36` | FREEFORM | 3857 | 0x5af3a8 |
| xbl.elf | Panel_truly_wqxga_dsc_vid.xml | `13ac9dc9-0092-4374-ae1a-06ff35950fd0` | FREEFORM | 4452 | 0x5b02c0 |
| xbl.elf | Panel_truly_wqxga_dual_cmd.xml | `fc6315f9-f8fe-4222-a1e3-226df55d7592` | FREEFORM | 3577 | 0x5b1428 |
| xbl.elf | Panel_truly_wqxga_dual_vid.xml | `95e7b040-26a2-4511-9abb-1d95d6da7082` | FREEFORM | 4117 | 0x5b2228 |
| xbl.elf | Panel_sharp_4k_dsc_cmd.xml | `8bc595b7-391a-4a9a-8256-5b9983b30392` | FREEFORM | 2845 | 0x5b3240 |
| xbl.elf | Panel_sharp_4k_dsc_vid.xml | `19b58acd-b1f8-4078-b9a5-a33584b680e2` | FREEFORM | 2762 | 0x5b3d60 |
| xbl.elf | Panel_sharp_1080p_cmd.xml | `0ae323d6-2ebe-11e8-8349-9ba636a0d80c` | FREEFORM | 2289 | 0x5b4830 |
| xbl.elf | Panel_truly_1080p_cmd.xml | `87273b42-311d-11e8-9324-dfb2dadfc3d1` | FREEFORM | 3526 | 0x5b5128 |
| xbl.elf | Panel_truly_1080p_vid.xml | `bafd3200-311d-11e8-8651-0fb3cacf38fb` | FREEFORM | 4034 | 0x5b5ef0 |
| xbl.elf | Panel_boe_amoled_wqhd_dsc_cmd.xml | `88ca5abf-d0ac-4093-a68c-0cfae1ef9635` | FREEFORM | 3191 | 0x5b6eb8 |
| xbl.elf | Panel_boe_amoled_wqhd_dsc_vid.xml | `6523a5c9-91cb-45c0-a2dc-25997cf23369` | FREEFORM | 2999 | 0x5b7b30 |
| xbl.elf | Panel_boe_amoled_fhd_dsc_cmd.xml | `d7170685-5965-4b44-9305-37cdb199b9be` | FREEFORM | 3119 | 0x5b86e8 |
| xbl.elf | Panel_primary_sharp_1080p_cmd.xml | `2bca3b86-e175-4609-ac7f-207908b89c75` | FREEFORM | 2254 | 0x5b9318 |
| xbl.elf | Panel_secondary_truly_1080p_cmd.xml | `6343a5e1-e477-452a-b62c-1560c4cbd9f5` | FREEFORM | 3481 | 0x5b9be8 |
| xbl.elf | Panel_secondary_truly_1080p_vid.xml | `151c5d22-957f-4861-a605-e27154bbda25` | FREEFORM | 3936 | 0x5ba988 |
| xbl.elf | Panel_J2_38_0c_0a_amoled_dsc_cmd.xml | `f07b31b1-2881-4279-b5c5-7893be5e57f5` | FREEFORM | 3305 | 0x5bb8e8 |
| xbl.elf | Panel_J2_P2_1_38_0c_0a_amoled_dsc_cmd.xml | `047db9c9-34eb-4ddf-ae78-7e817306b995` | FREEFORM | 3318 | 0x5bc5d8 |
| xbl.elf | Panel_J2_42_02_0b_amoled_dsc_cmd.xml | `f961ecd7-53ad-4a52-bb53-1a7990e8c1cc` | FREEFORM | 3292 | 0x5bd2d0 |
| xbl.elf | Panel_J2_P1_42_02_0b_amoled_dsc_cmd.xml | `342b4484-a21c-4d3d-abd7-f1d451d6ec36` | FREEFORM | 3216 | 0x5bdfb0 |
| xbl.elf | Panel_J2_P2_1_42_02_0b_amoled_dsc_cmd.xml | `1e865d95-bf7e-484c-95cc-ce330e6135ec` | FREEFORM | 3598 | 0x5bec40 |
| xbl.elf | Panel_J2_MP_42_02_0b_amoled_dsc_cmd.xml | `9c5cce01-f224-491f-8663-5d72789de3db` | FREEFORM | 3587 | 0x5bfa50 |
| xbl.elf | Panel_J1S_42_02_0a_amoled_dsc_cmd.xml | `e1e6ba0e-ffa9-49f6-b12f-ee91173b055c` | FREEFORM | 3580 | 0x5c0858 |
| xbl.elf | Panel_K11A_38_08_0a_amoled_dsc_cmd.xml | `4fd1327d-da2c-4c68-a8e9-9ffd79c40549` | FREEFORM | 3738 | 0x5c1658 |
| xbl.elf | Panel_j11_38_08_0a_fhd_cmd.xml | `85f54abd-6bbe-48eb-9699-37b6c68bcaaf` | FREEFORM | 2758 | 0x5c24f8 |
| xbl.elf | Panel_J1T_38_0c_0a_amoled_dsc_cmd.xml | `ad2628e7-35ee-4208-9893-b8057e5d3789` | FREEFORM | 3234 | 0x5c2fc0 |
| xbl.elf | Panel_J3S_37_02_0a_lcd_dsc_vid.xml | `85fbe80e-c122-4d73-b5e7-2feb8cb98016` | FREEFORM | 3494 | 0x5c3c68 |
| xbl.elf | Panel_K81_42_02_0a_dualdsi_cphy_lcd_vid.xml | `2962bfba-d7e7-4f37-a4c6-e28f7b5a685a` | FREEFORM | 5675 | 0x5c4a10 |
| xbl.elf | Panel_K81_35_02_0b_dualdsi_cphy_lcd_vid.xml | `c3f9fa09-0b18-b0f8-7aa7-10f761a6c699` | FREEFORM | 5895 | 0x5c6040 |
| xbl.elf | Panel_L81A_42_04_0a_dualdsi_dphy_lcd_vid.xml | `61b56a1a-ac10-11ec-bd91-679ae72869a8` | FREEFORM | 4789 | 0x5c7748 |
| xbl.elf | Panel_M82_36_02_0a_dualdsi_dphy_lcd_vid.xml | `de5e22d9-9a6c-49cd-9894-ca619d584ce2` | FREEFORM | 5270 | 0x5c8a00 |
| xbl.elf | Panel_M82_42_02_0b_dualdsi_dphy_lcd_vid.xml | `b235fc23-dc25-4e94-a2b5-d8e728a9089d` | FREEFORM | 4424 | 0x5c9e98 |
| xbl.elf | Panel_nt36860_wqhd_dsc_cmd.xml | `8f276ee4-e75e-4c3b-8bcc-c37771e26478` | FREEFORM | 4576 | 0x5cafe0 |
| xbl.elf | Panel_nt36860_wqhd_dsc_vid.xml | `6f2d4884-d8a0-11e9-af7a-d77b1fe990ec` | FREEFORM | 4555 | 0x5cc1c0 |
| xbl.elf | Panel_J2S_MP_42_02_0a_amoled_dsc_cmd.xml | `189b1aa7-8c72-4547-8eeb-b4ffd7500282` | FREEFORM | 3591 | 0x5cd390 |
| xbl.elf | Panel_J2S_MP_42_02_0b_amoled_dsc_cmd.xml | `fbc172e3-d704-431b-8358-2a6e7c714d06` | FREEFORM | 3099 | 0x5ce198 |
| xbl.elf | Panel_L3A_MP_42_02_0a_amoled_dsc_cmd.xml | `608d5dba-0ec0-4bb9-8bfc-1bd132603084` | FREEFORM | 3722 | 0x5cedb8 |
| xbl.elf | Panel_J2_MP_42_02_0b_POST_amoled_dsc_cmd.xml | `2af770ed-4ba4-48c7-8c09-b614383647d3` | FREEFORM | 3112 | 0x5cfc48 |
| xbl.elf | battery_symbol_Soc10.bmp | `3e5584ed-05d4-4267-9048-0d47f76f4248` | FREEFORM | 65568 | 0x5d0870 |
| xbl.elf | battery_symbol_NoBattery.bmp | `4753e815-ddd8-402d-bf69-9b8c4eb7573e` | FREEFORM | 92 | 0x5e0890 |
| xbl.elf | battery_symbol_Nocharger.bmp | `03ded53e-becd-428f-9f79-5aba64c58445` | FREEFORM | 92 | 0x5e08f0 |
| xbl.elf | battery_symbol_LowBatteryCharging.bmp | `8b86cd38-c772-4fcf-85aa-345b2b3c1ab4` | FREEFORM | 187762 | 0x5e0950 |
| xbl.elf | battery_symbol_LowBattery.bmp | `3fd97907-93f1-4349-af3c-3b68b0a5e626` | FREEFORM | 187746 | 0x60e6c8 |
| xbl.elf | tsens_thermal_symbol.bmp | `e2ea5a4f-98bd-4203-ab49-399505ddfb7d` | FREEFORM | 84 | 0x63c430 |
| xbl.elf | tsens_thermal_err_symbol.bmp | `c72fb1a9-5527-4e13-bac4-f671d0330145` | FREEFORM | 92 | 0x63c488 |
| xbl.elf | SecParti.cfg | `a1e235de-e825-4591-9623-c43175811826` | FREEFORM | 4445 | 0x63c4e8 |
| xbl.elf | uefipil.cfg | `21e9bdd9-6c3f-4f10-84a5-bbec322741f1` | FREEFORM | 5601 | 0x63d648 |
| xbl.elf | QcomChargerCfg.cfg | `45fe4b7c-150c-45da-a021-4beb2048ec6f` | FREEFORM | 40310 | 0x63ec30 |
| xbl.elf | BATTERY.PROVISION | `f780c779-dd7c-47cd-bd1a-5eb414c51704` | FREEFORM | 29053 | 0x6489a8 |
| xbl.elf | GY.BATTERY.PROVISION | `2580262c-6cfd-4bf0-bdd9-2ce2ba612fb9` | FREEFORM | 7774 | 0x64fb28 |
| xbl.elf | NVT.BATTERY.PROVISION | `b538d218-a2a5-4073-a725-8d9ae349d041` | FREEFORM | 7775 | 0x651988 |
| xbl.elf | BATTERY.PROVISION1 | `984fbc3c-3860-4282-baf5-87513350e29d` | FREEFORM | 7312 | 0x6537e8 |
| xbl.elf | BATTERY.PROVISION2 | `73315170-e849-4e57-bd96-f9107b85b1ae` | FREEFORM | 7329 | 0x655478 |
| xbl.elf | SUNWODA.M82.BATTERY.PROVISION | `fc41d4c6-31f0-450d-a666-fe4738c20f8a` | FREEFORM | 7351 | 0x657120 |
| abl.elf |  | `9e21fd93-9c72-4c15-8c4b-e77f1db2d792` | VOLUME_IMAGE | 164516 | 0x3048 |
| abl.elf |  | `ffffffff-ffff-ffff-ffff-ffffffffffff` | PAD | 44 | 0x50 |
| imagefv.elf |  | `072be68a-6ec0-b209-9b83-276f017ebeaa` | VOLUME_IMAGE | 56478 | 0x3048 |
| imagefv.elf |  | `ffffffff-ffff-ffff-ffff-ffffffffffff` | PAD | 44 | 0x50 |
| imagefv.elf | battery_symbol_Soc10.bmp | `3e5584ed-05d4-4267-9048-0d47f76f4248` | FREEFORM | 65568 | 0x80 |
| imagefv.elf | battery_symbol_NoBattery.bmp | `4753e815-ddd8-402d-bf69-9b8c4eb7573e` | FREEFORM | 92 | 0x100a0 |
| imagefv.elf | battery_symbol_Nocharger.bmp | `03ded53e-becd-428f-9f79-5aba64c58445` | FREEFORM | 92 | 0x10100 |
| imagefv.elf | battery_symbol_LowBatteryCharging.bmp | `8b86cd38-c772-4fcf-85aa-345b2b3c1ab4` | FREEFORM | 187762 | 0x10160 |
| imagefv.elf | battery_symbol_LowBattery.bmp | `3fd97907-93f1-4349-af3c-3b68b0a5e626` | FREEFORM | 187746 | 0x3ded8 |
| imagefv.elf | tsens_thermal_symbol.bmp | `e2ea5a4f-98bd-4203-ab49-399505ddfb7d` | FREEFORM | 84 | 0x6bc40 |
| imagefv.elf | tsens_thermal_err_symbol.bmp | `c72fb1a9-5527-4e13-bac4-f671d0330145` | FREEFORM | 92 | 0x6bc98 |
| imagefv.elf | battery_symbol_DebugBoot.bmp | `b0f8d1be-5353-4812-b1f6-07e7768204cc` | FREEFORM | 82290 | 0x6bcf8 |
| imagefv.elf | battery_symbol_DebugStay.bmp | `f9e8f683-e065-4e09-b4f9-0230d7cecd08` | FREEFORM | 79050 | 0x7fe70 |
| imagefv.elf | logo.img | `998587ad-35f5-3787-1177-c30d252bcb06` | FREEFORM | 122932 | 0x93340 |

## DXE apriori dispatch order (84 GUIDs, 84 resolved to names)

1. DxeCore `d6a2cb7f-6a18-4e2f-b43b-9920a733700a` size=172080
2. EnvDxe `90a49afd-422f-08ae-9611-e788d3804845` size=65590
3. RscRtDxe `d93ce3d8-a7eb-4730-8c8e-cc466a9ecc3c` size=41018
4. SCHandlerRtDxe `6c2004ef-4e0e-4be4-b14c-340eb4aa5891` size=32854
5. RuntimeDxe `b601f8c4-43b7-4784-95b1-f4226cb40cee` size=36926
6. ArmCpuDxe `b8d9777e-d72a-451f-9bdb-bafb52a68415` size=53308
7. ArmGicDxe `de371f7c-dec4-4d21-adf1-593abcc15882` size=36940
8. MetronomeDxe `4c6e0267-c77d-410d-8100-1495911a989d` size=28738
9. ArmTimerDxe `49ea041e-6752-42ca-b0b1-7344fe2546b7` size=32848
10. SmemDxe `f541d663-4a48-40aa-aabf-ff158ccae34c` size=41016
11. DALSys `8e9bd160-b184-11df-94e2-0800200c9a66` size=344134
12. HWIODxeDriver `af9763a2-033b-4109-8e17-56a98d380c92` size=36948
13. ChipInfo `10e193df-9966-44e7-b17c-59dd831e20fc` size=45146
14. PlatformInfoDxeDriver `b105211b-bbbd-4add-a3b0-d1cf4a52154c` size=36964
15. HALIOMMU `9a00771f-36d4-4dd5-8916-c48ed9b16b86` size=45326
16. ULogDxe `e43128a8-8692-42b6-8afa-676158578d18` size=77880
17. CmdDbDxe `aba01ff8-2ccb-4e12-8b2e-cd3f4a742993` size=32826
18. PwrUtilsDxe `0401b830-bff9-44a2-a5f6-95734a33c017` size=32832
19. NpaDxe `cb29f4d1-7f37-4692-a416-93e82e219711` size=81974
20. RpmhDxe `cb29f4d1-7f37-4692-a416-93e82e219766` size=65608
21. PdcDxe `b43c22db-6333-490c-872d-0a73439059fd` size=32822
22. VcsDxe `8bd3b475-401a-4b0b-9315-edee61a1eae5` size=49238
23. ClockDxe `4db5dea6-5302-4d1a-8a82-677a683b0d29` size=217178
24. SPMI `2a7b4bef-80cd-49e1-b473-374ba4d673fc` size=45106
25. ShmBridgeDxe `9c1eb71f-dd6c-4ed5-9f6a-5cc0ca789f16` size=36930
26. ScmDxe `2d7a83e3-e343-4ffb-9109-631f2ee11694` size=49222
27. DALTLMM `8681cc5a-0df6-441e-b4b8-e915c538f067` size=36936
28. ResetRuntimeDxe `3ae17db7-3cc5-4b89-9304-9549211057ef` size=41048
29. PmicDxe `5776232e-082d-4b75-9a0e-fe1d13f7a5d9` size=192600
30. DiskIoDxe `6b38f7b4-ad98-40e9-9093-aca2b5a253c4` size=45108
31. PartitionDxe `1fa1f39e-feff-4aae-bd7b-38a070a3b609` size=49210
32. EnglishDxe `cd3bafb6-50fb-4fe8-8e4e-ab74d2c1a600` size=32822
33. FvSimpleFileSystem `907125c0-a5f1-11e3-a3fe-a3198b49350c` size=45126
34. SdccDxe `f10f76db-42c1-533f-34a8-69be24653110` size=110680
35. UFSDxe `0d35cd8e-97ea-4f9a-96af-0f0d89f76567` size=118870
36. Fat `961578fe-b6b7-44c3-af35-6bc705cd2b1f` size=65576
37. TzDxe `6925fad3-e243-4b69-ad61-3f978c8abc60` size=61508
38. VariableDxe `2b0ecdce-01ae-446e-9ffd-c4217de0340f` size=49216
39. FeatureEnablerDxe `1c04f529-0612-4319-9315-b2e75c16810a` size=32836
40. QcomWDogDxe `040e1e61-0afb-411b-9ec9-00f3fc59cc13` size=32832
41. DDRInfoDxe `7db0793a-4402-4be1-906e-d0fabad2707e` size=41022
42. SPI `7a32bd23-f735-4f57-aa1a-447d2fe3be0d` size=41076
43. I2C `04de8591-d2b3-4077-bbbe-b12070094eb6` size=41076
44. DisplayDxe `4138022f-06c7-4f79-9c94-7e33b511a4e7` size=315614
45. PILProxyDxe `8cf9c920-d5e6-4dac-bef9-6e6a4eec7add` size=36960
46. PILDxe `1d317734-4083-47c6-83ea-e3a42f2a6bff` size=110662
47. SPSSDxe `5d787b6c-6254-43f5-a7a8-cb25329cf97e` size=45128
48. CPRDxe `1b52138d-3fa3-4e50-b958-20887353f809` size=65606
49. WatchdogTimer `f099d67f-71ae-4c36-b2a3-dceb0eb2b7d8` size=32852
50. ASN1X509Dxe `c2f9a4f5-f7b4-43e7-ba99-5ea804cc103a` size=41016
51. SecRSADxe `32c71e68-83a8-46ed-aed1-094e71b12057` size=41012
52. VerifiedBootDxe `a25f5839-4d55-428f-8f0b-5ce1d565f53e` size=61512
53. EmbeddedMonotonicCounter `37795ba0-e1cf-4ed5-bd8b-16df6bcb1e1a` size=32858
54. RealTimeClock `b336f62d-4135-4a55-ae4e-4971bbf0885d` size=36932
55. PrintDxe `79e4a61c-ed73-4312-94fe-e3e7563362a9` size=32826
56. DevicePathDxe `9b680fce-ad6b-4f3a-b60b-f59899003443` size=73796
57. CapsuleRuntimeDxe `42857f0a-13f2-4b21-8a23-53d3f714b840` size=32860
58. HiiDatabase `348c4d62-bfbd-4882-9ece-c80bb1c4783b` size=143424
59. FontDxe `ed15ffd5-bc96-4107-9118-95366600188e` size=41068
60. QcomBds `5a50aa81-c3ae-4608-a0e3-41a2e69baf94` size=106552
61. VibratorDxe `82c22dec-6375-4a61-aae1-573b137a3dec` size=61572
62. AdcDxe `5a5cb8ca-9382-4e0c-b383-77fb517cd9eb` size=41046
63. UsbPwrCtrlDxe `11faed4c-b21f-4d88-8e48-c4c28a1e50df` size=36932
64. QcomChargerDxeLA `4bce7f36-428e-4393-99e3-7e0844404dba` size=139338
65. ChargerExDxe `2e3042f3-2bb9-463f-8866-56d75b7c4ab0` size=32834
66. UsbfnDwc3Dxe `94f8a6a7-dc34-4101-88c1-99179cceae83` size=102750
67. XhciPciEmulation `beb12bee-f6e1-11e1-9fb8-6c626de4aeb1` size=45362
68. XhciDxe `b7f50e91-a759-412c-ade4-dcd03e7f7c28` size=94256
69. UsbBusDxe `240612b7-a063-11d4-9a3a-0090273fc14d` size=77876
70. UsbKbDxe `2d2e62cf-9ecf-43b7-8219-94e7fc713dfe` size=53298
71. UsbMassStorageDxe `9fb4b4a7-42c0-4bcd-8540-9bcc6711f83e` size=49220
72. UsbConfigDxe `cd823a4d-7dec-4531-ae5d-4134fa4127b8` size=94342
73. ButtonsDxe `5bd181db-0487-4f1a-ae73-820e165611b3` size=41090
74. TsensDxe `f09ad92e-485c-9cdb-3e05-3385c38f94cc` size=32842
75. LimitsDxe `f09ad92e-4e91-490f-ab99-e69939b840b2` size=69684
76. GpiDxe `569ea0de-b557-4043-84cf-01103fe516e5` size=86282
77. HashDxe `3adf8dda-1850-44c5-8c63-bb991849bc6f` size=102448
78. CipherDxe `5f0937cd-73f9-445e-b320-bb6fd5d3cbde` size=98356
79. MacDxe `20583a66-3c26-4d9e-9a8c-e2dfa2914015` size=98350
80. RngDxe `b0d3689e-11f8-43c6-8ece-023a29cec35b` size=32814
81. SimpleTextInOutSerial `857a8741-0eec-43bd-9482-27d14ed47d72` size=32852
82. ConPlatformDxe `51ccf399-4fdf-4e55-a45b-e123f84d456a` size=41022
83. ConSplitterDxe `408edcec-cf6d-477c-a5a8-b4844e3de281` size=57406
84. GraphicsConsoleDxe `cccb0c28-4b24-11d5-9a5a-0090273fc14d` size=49222

## Notes

- xbl_config.elf: no _FVH firmware volume (not a DXE FV image)
- uefi_sec.mbn: no _FVH firmware volume (not a DXE FV image)
- xbl_config.elf: ELF config image, no FV/DXE (DDR/PMIC config strings, segments in JSON).
- imagefv.elf: resource FV only (battery/logo freeform), no DXE.
- uefi_sec.mbn: no FV found by _FVH scan.
- uefi-enuma repo: already present at repos/uefi-enuma (shallow, 766M); fetch --depth 1 origin main verified HEAD == origin/main == 7a1acbb710674378bfce53b64ad4729c613d6ba7 (2026-12-29), clean tree. Repo code was not built/executed in this task.
- Incident during task: rom/extracted/ was emptied by a parallel process at ~01:32 (disk free 10G->31G); the 5 images above were re-extracted read-only from rom/enuma_images_...tgz (only those members) and sha256 match the pre-incident values. Original tgz untouched; other extracted members were NOT restored.
