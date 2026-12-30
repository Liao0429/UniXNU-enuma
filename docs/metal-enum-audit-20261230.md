# Metal enum audit 2026-12-30 (enuma stub sysroot)

Source of truth: apple/metal-cpp commit 8cdde68ae36a636c84cbb48ebcbc8f3b60251ea0, Metal/*.hpp (Apple official, Apache-2.0), fetched via GitHub connector 2026-12-30. Cross-checks: Microsoft Xamarin/.NET MTLPixelFormat binding table; in-tree NativeMetal schema/include/native_metal/resource_contract.h + rust/native-metal-v2-ffi format map (both already had true pixel values); objc2-metal for MTLResource shift/mask constants; NAS Mesa Turnip tu_formats.cc confirms Vulkan ETC2/EAC format existence only (no Metal numerics). Local IPSW: OS dmg present but not mounted / no extracted DSC headers on NAS (os-mount empty), so no IPSW-derived values used.

Stub audited: gpu-sdk-test/sysroot/System/Library/Frameworks/Metal.framework/Versions/A/Headers/Metal.h (494 enum constants) + gpu-sdk-test/make-gpu-sysroot.py template (7). Result before fix: 366 correct, 118 wrong, 10 not in metal-cpp enums (see specials). After fix: 493 constants, 0 wrong vs metal-cpp; remaining non-metal-cpp names are explained below. ObjC++ syntax+static-assert probe on NAS with -isysroot sysroot: PROBE-OK.

## Wrong values fixed (old -> true)

### BindingType (MTLArgument.hpp, 2)

| constant | old | true |
|---|---:|---:|
| MTLBindingTypeObjectPayload | 28 | 34 |
| MTLBindingTypeTensor | 29 | 37 |

### DataType (MTLDataType.hpp, 13)

| constant | old | true |
|---|---:|---:|
| MTLDataTypeLong | 61 | 81 |
| MTLDataTypeLong2 | 62 | 82 |
| MTLDataTypeLong3 | 63 | 83 |
| MTLDataTypeLong4 | 64 | 84 |
| MTLDataTypeULong | 65 | 85 |
| MTLDataTypeULong2 | 66 | 86 |
| MTLDataTypeULong3 | 67 | 87 |
| MTLDataTypeULong4 | 68 | 88 |
| MTLDataTypeTensor | 125 | 140 |
| MTLDataTypeDepthStencilState | 126 | 139 |
| MTLDataTypeComputePipeline | 127 | 79 |
| MTLDataTypeRenderPipeline | 128 | 78 |
| MTLDataTypeIndirectCommandBuffer | 129 | 80 |

### DynamicLibraryError (MTLDynamicLibrary.hpp, 2)

| constant | old | true |
|---|---:|---:|
| MTLDynamicLibraryErrorDependencyLoadFailure | 3 | 4 |
| MTLDynamicLibraryErrorUnsupported | 4 | 5 |

### PixelFormat (MTLPixelFormat.hpp, 48)

| constant | old | true |
|---|---:|---:|
| MTLPixelFormatBC4_RUnorm | 136 | 140 |
| MTLPixelFormatBC4_RSnorm | 137 | 141 |
| MTLPixelFormatBC5_RGUnorm | 138 | 142 |
| MTLPixelFormatBC5_RGSnorm | 139 | 143 |
| MTLPixelFormatBC6H_RGBFloat | 140 | 150 |
| MTLPixelFormatBC6H_RGBUfloat | 141 | 151 |
| MTLPixelFormatBC7_RGBAUnorm | 142 | 152 |
| MTLPixelFormatBC7_RGBAUnorm_sRGB | 143 | 153 |
| MTLPixelFormatEAC_RGBA8 | 184 | 178 |
| MTLPixelFormatEAC_RGBA8_sRGB | 185 | 179 |
| MTLPixelFormatASTC_4x4_LDR | 186 | 204 |
| MTLPixelFormatASTC_5x4_LDR | 187 | 205 |
| MTLPixelFormatASTC_5x5_LDR | 188 | 206 |
| MTLPixelFormatASTC_6x5_LDR | 189 | 207 |
| MTLPixelFormatASTC_6x6_LDR | 190 | 208 |
| MTLPixelFormatASTC_8x5_LDR | 191 | 210 |
| MTLPixelFormatASTC_8x6_LDR | 192 | 211 |
| MTLPixelFormatASTC_8x8_LDR | 193 | 212 |
| MTLPixelFormatASTC_10x5_LDR | 194 | 213 |
| MTLPixelFormatASTC_10x6_LDR | 195 | 214 |
| MTLPixelFormatASTC_10x8_LDR | 196 | 215 |
| MTLPixelFormatASTC_10x10_LDR | 197 | 216 |
| MTLPixelFormatASTC_12x10_LDR | 198 | 217 |
| MTLPixelFormatASTC_12x12_LDR | 199 | 218 |
| MTLPixelFormatASTC_4x4_sRGB | 200 | 186 |
| MTLPixelFormatASTC_5x4_sRGB | 201 | 187 |
| MTLPixelFormatASTC_5x5_sRGB | 202 | 188 |
| MTLPixelFormatASTC_6x5_sRGB | 203 | 189 |
| MTLPixelFormatASTC_6x6_sRGB | 204 | 190 |
| MTLPixelFormatASTC_8x5_sRGB | 205 | 192 |
| MTLPixelFormatASTC_8x6_sRGB | 206 | 193 |
| MTLPixelFormatASTC_8x8_sRGB | 207 | 194 |
| MTLPixelFormatASTC_10x5_sRGB | 208 | 195 |
| MTLPixelFormatASTC_10x6_sRGB | 209 | 196 |
| MTLPixelFormatASTC_10x8_sRGB | 210 | 197 |
| MTLPixelFormatASTC_10x10_sRGB | 211 | 198 |
| MTLPixelFormatASTC_12x10_sRGB | 212 | 199 |
| MTLPixelFormatASTC_12x12_sRGB | 213 | 200 |
| MTLPixelFormatASTC_8x5_HDR | 227 | 228 |
| MTLPixelFormatASTC_8x6_HDR | 228 | 229 |
| MTLPixelFormatASTC_8x8_HDR | 229 | 230 |
| MTLPixelFormatASTC_10x5_HDR | 230 | 231 |
| MTLPixelFormatASTC_10x6_HDR | 231 | 232 |
| MTLPixelFormatASTC_10x8_HDR | 232 | 233 |
| MTLPixelFormatASTC_10x10_HDR | 233 | 234 |
| MTLPixelFormatASTC_12x10_HDR | 234 | 235 |
| MTLPixelFormatASTC_12x12_HDR | 235 | 236 |
| MTLPixelFormatDepth32Float_Stencil8 | 255 | 260 |

### TextureCompressionType (MTLTexture.hpp, 2)

| constant | old | true |
|---|---:|---:|
| MTLTextureCompressionTypeLossy | 0 | 1 |
| MTLTextureCompressionTypeLossless | 1 | 0 |

### VertexFormat (MTLVertexDescriptor.hpp, 51)

| constant | old | true |
|---|---:|---:|
| MTLVertexFormatUChar | 1 | 45 |
| MTLVertexFormatUChar2 | 2 | 1 |
| MTLVertexFormatUChar3 | 3 | 2 |
| MTLVertexFormatUChar4 | 4 | 3 |
| MTLVertexFormatChar | 5 | 46 |
| MTLVertexFormatChar2 | 6 | 4 |
| MTLVertexFormatChar3 | 7 | 5 |
| MTLVertexFormatChar4 | 8 | 6 |
| MTLVertexFormatUCharNormalized | 9 | 47 |
| MTLVertexFormatUChar2Normalized | 10 | 7 |
| MTLVertexFormatUChar3Normalized | 11 | 8 |
| MTLVertexFormatUChar4Normalized | 12 | 9 |
| MTLVertexFormatCharNormalized | 13 | 48 |
| MTLVertexFormatChar2Normalized | 14 | 10 |
| MTLVertexFormatChar3Normalized | 15 | 11 |
| MTLVertexFormatChar4Normalized | 16 | 12 |
| MTLVertexFormatUShort | 17 | 49 |
| MTLVertexFormatUShort2 | 18 | 13 |
| MTLVertexFormatUShort3 | 19 | 14 |
| MTLVertexFormatUShort4 | 20 | 15 |
| MTLVertexFormatShort | 21 | 50 |
| MTLVertexFormatShort2 | 22 | 16 |
| MTLVertexFormatShort3 | 23 | 17 |
| MTLVertexFormatShort4 | 24 | 18 |
| MTLVertexFormatUShortNormalized | 25 | 51 |
| MTLVertexFormatUShort2Normalized | 26 | 19 |
| MTLVertexFormatUShort3Normalized | 27 | 20 |
| MTLVertexFormatUShort4Normalized | 28 | 21 |
| MTLVertexFormatShortNormalized | 29 | 52 |
| MTLVertexFormatShort2Normalized | 30 | 22 |
| MTLVertexFormatShort3Normalized | 31 | 23 |
| MTLVertexFormatShort4Normalized | 32 | 24 |
| MTLVertexFormatHalf | 33 | 53 |
| MTLVertexFormatHalf2 | 34 | 25 |
| MTLVertexFormatHalf3 | 35 | 26 |
| MTLVertexFormatHalf4 | 36 | 27 |
| MTLVertexFormatFloat | 37 | 28 |
| MTLVertexFormatFloat2 | 38 | 29 |
| MTLVertexFormatFloat3 | 39 | 30 |
| MTLVertexFormatFloat4 | 40 | 31 |
| MTLVertexFormatInt | 41 | 32 |
| MTLVertexFormatInt2 | 42 | 33 |
| MTLVertexFormatInt3 | 43 | 34 |
| MTLVertexFormatInt4 | 44 | 35 |
| MTLVertexFormatUInt | 45 | 36 |
| MTLVertexFormatUInt2 | 46 | 37 |
| MTLVertexFormatUInt3 | 47 | 38 |
| MTLVertexFormatUInt4 | 48 | 39 |
| MTLVertexFormatInt1010102Normalized | 49 | 40 |
| MTLVertexFormatUInt1010102Normalized | 50 | 41 |
| MTLVertexFormatUChar4Normalized_BGRA | 51 | 42 |

## Special cases

- MTLAttributeStrideStatic: 0xFFFFFFFF (enum) -> ((NSUInteger)-1) macro. True type is NSUInteger const = NSUIntegerMax (metal-cpp MTLArgumentEncoder.hpp).
- MTLDataTypeVoid: 130 -> 61. Not in public SDK/metal-cpp; 61 is the private runtime type code (in-tree NativeAdrenoMetalV2.mm comment, gap between Pointer=60 and R8Unorm=62). Flagged private in header.
- MTLBufferSparseTier2=2: removed. SDK has only None=0, Tier1=1 (MTLResource.hpp); TextureSparseTier2=2 is real and kept.
- MTLDynamicLibraryErrorUnresolvedInstallName=3: added (was missing, causing DependencyLoadFailure/Unsupported to be off by one).
- MTLResourceCPUCacheModeShift/Mask=0/15, StorageModeShift/Mask=4/240, HazardTrackingModeShift/Mask=8/768: verified correct vs objc2-metal resource.rs (0xf<<0, 0xf<<4, 0x3<<8). Kept.
- MTLResourceStorageModeSharedDummy=0: internal dummy, not SDK. Kept, harmless.
- Generator: make-gpu-sysroot.py Metal template expanded from 6 to the same 82 corrected MTLPixelFormat values; extra framework headers are no longer overwritten on rerun (hand-expanded sysroot Metal.h would otherwise be clobbered by the minimal template).
- Not verified / not in scope: enum groups absent from stub (e.g. most of the 152 pixel formats, MTL4*), private/internal formats (e.g. RGB8Unorm internal 300-series in FFI map vs public 45), and any runtime behaviour on device. No tablet flash, no partition change.
