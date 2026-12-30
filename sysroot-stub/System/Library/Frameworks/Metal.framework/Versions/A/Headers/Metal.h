#pragma once
/* Enum values verified 2026-12-30 against apple/metal-cpp (commit 8cdde68ae36a636c84cbb48ebcbc8f3b60251ea0, Metal headers) + Microsoft Xamarin MTLPixelFormat binding + in-tree NativeMetal resource_contract.h/FFI map. Do not renumber sequentially: ASTC/BC/EAC/VertexFormat/DataType have gaps. */
@protocol MTLDrawable;
@protocol MTLResidencySet;
@protocol MTLLibrary; @protocol MTLFunction; @protocol MTLComputePipelineState; @protocol MTLRenderPipelineState; @class MTLCompileOptions;
typedef unsigned long MTLTextureUsage;
typedef unsigned long MTLTextureType; typedef unsigned long MTLStorageMode;
typedef unsigned long MTLStoreActionOptions;
typedef unsigned long MTLArgumentBuffersTier;
#include <Foundation/Foundation.h>
typedef unsigned long MTLCommandBufferStatus;
@class MTLTextureDescriptor; @class MTLAccelerationStructureDescriptor; @class MTLHeapDescriptor;
typedef NSUInteger MTLPixelFormat;
enum {
  MTLPixelFormatInvalid = 0,
  MTLPixelFormatBGRA8Unorm = 80,
  MTLPixelFormatBGRA8Unorm_sRGB = 81,
  MTLPixelFormatRGB10A2Unorm = 90,
  MTLPixelFormatBGR10A2Unorm = 94,
  MTLPixelFormatRGBA16Float = 115,
};
typedef NSUInteger MTLResourceOptions;
enum { MTLResourceStorageModeSharedDummy = 0 };
typedef struct { NSUInteger width, height, depth; } MTLSize;
typedef struct { NSUInteger x, y, z; } MTLOrigin;
static inline MTLSize MTLSizeMake(NSUInteger w, NSUInteger h, NSUInteger d) {
  MTLSize s; s.width = w; s.height = h; s.depth = d; return s;
}
static inline MTLOrigin MTLOriginMake(NSUInteger x, NSUInteger y, NSUInteger z) {
  MTLOrigin o; o.x = x; o.y = y; o.z = z; return o;
}
@protocol MTLResource; @protocol MTLTexture <MTLResource> @property (readonly) NSUInteger width; @property (readonly) NSUInteger height; @property (readonly) NSUInteger depth; @property (readonly) MTLPixelFormat pixelFormat; @property (readonly) MTLTextureType textureType; @property (readonly) NSUInteger mipmapLevelCount; @property (readonly) NSUInteger arrayLength; @property (readonly) NSUInteger sampleCount; @property (readonly) MTLStorageMode storageMode; @property (readonly) MTLTextureUsage usage; @end
@protocol MTLBuffer <MTLResource> @property (readonly) void *contents; @property (readonly) NSUInteger length; - (id<MTLTexture>)newTextureWithDescriptor:(MTLTextureDescriptor *)descriptor offset:(NSUInteger)offset bytesPerRow:(NSUInteger)bytesPerRow; @end
@protocol MTLBlitCommandEncoder <NSObject>
- (void)copyFromBuffer:(id<MTLBuffer>)sourceBuffer
          sourceOffset:(NSUInteger)sourceOffset
     sourceBytesPerRow:(NSUInteger)sourceBytesPerRow
   sourceBytesPerImage:(NSUInteger)sourceBytesPerImage
            sourceSize:(MTLSize)sourceSize
             toTexture:(id<MTLTexture>)destinationTexture
      destinationSlice:(NSUInteger)destinationSlice
      destinationLevel:(NSUInteger)destinationLevel
     destinationOrigin:(MTLOrigin)destinationOrigin;
- (void)copyFromTexture:(id<MTLTexture>)sourceTexture sourceSlice:(NSUInteger)sourceSlice sourceLevel:(NSUInteger)sourceLevel sourceOrigin:(MTLOrigin)sourceOrigin sourceSize:(MTLSize)sourceSize toBuffer:(id<MTLBuffer>)destinationBuffer destinationOffset:(NSUInteger)destinationOffset destinationBytesPerRow:(NSUInteger)destinationBytesPerRow destinationBytesPerImage:(NSUInteger)destinationBytesPerImage options:(NSUInteger)options;
- (void)copyFromBuffer:(id<MTLBuffer>)sourceBuffer sourceOffset:(NSUInteger)sourceOffset sourceBytesPerRow:(NSUInteger)sourceBytesPerRow sourceBytesPerImage:(NSUInteger)sourceBytesPerImage sourceSize:(MTLSize)sourceSize toTexture:(id<MTLTexture>)destinationTexture destinationSlice:(NSUInteger)destinationSlice destinationLevel:(NSUInteger)destinationLevel destinationOrigin:(MTLOrigin)destinationOrigin options:(NSUInteger)options;
- (void)copyFromTexture:(id<MTLTexture>)sourceTexture sourceSlice:(NSUInteger)sourceSlice sourceLevel:(NSUInteger)sourceLevel sourceOrigin:(MTLOrigin)sourceOrigin sourceSize:(MTLSize)sourceSize toTexture:(id<MTLTexture>)destinationTexture destinationSlice:(NSUInteger)destinationSlice destinationLevel:(NSUInteger)destinationLevel destinationOrigin:(MTLOrigin)destinationOrigin;
- (void)endEncoding;
@end
@protocol CAMetalDrawable;
@protocol MTLCommandBuffer <NSObject> - (void)useResidencySet:(id<MTLResidencySet>)residencySet; - (void)useResidencySets:(const id<MTLResidencySet> [])residencySets count:(NSUInteger)count; @property (readonly) MTLCommandBufferStatus status; @property (readonly) NSError *error; - (void)waitUntilCompleted; - (void)waitUntilScheduled;
- (id<MTLBlitCommandEncoder>)blitCommandEncoder;
- (void)presentDrawable:(id<MTLDrawable>)drawable;
- (void)commit;
@end
@protocol MTLCommandQueue <NSObject>
- (id<MTLCommandBuffer>)commandBuffer;
@end
@protocol MTLDevice <NSObject>
- (id<MTLCommandQueue>)newCommandQueue;
- (id<MTLBuffer>)newBufferWithLength:(NSUInteger)length options:(MTLResourceOptions)options;
- (id<MTLTexture>)newTextureWithDescriptor:(MTLTextureDescriptor *)descriptor;
- (id<MTLLibrary>)newLibraryWithSource:(NSString *)source options:(MTLCompileOptions *)options error:(NSError **)error;
- (id<MTLComputePipelineState>)newComputePipelineStateWithFunction:(id<MTLFunction>)computeFunction error:(NSError **)error;
- (id<MTLCommandQueue>)newCommandQueueWithMaxCommandBufferCount:(NSUInteger)maxCount;
@property (readonly) MTLArgumentBuffersTier argumentBuffersSupport;
@property (readonly) NSString *name;
@property (readonly) unsigned long long registryID;
- (id<MTLBuffer>)newBufferWithBytesNoCopy:(void *)pointer
                                  length:(NSUInteger)length
                                 options:(MTLResourceOptions)options
                             deallocator:(void (^)(void *, NSUInteger))deallocator;
@end
#ifdef __cplusplus
extern "C" {
#endif
id<MTLDevice> MTLCreateSystemDefaultDevice(void);
#ifdef __cplusplus
}
#endif
enum { MTLPixelFormatBGRA10_XR = 552, MTLPixelFormatBGRA10_XR_sRGB = 553, MTLPixelFormatBGR10_XR = 554, MTLPixelFormatBGR10_XR_sRGB = 555 };
typedef NSUInteger MTLStorageMode;
enum { MTLStorageModeShared = 0, MTLStorageModeManaged = 1, MTLStorageModePrivate = 2, MTLStorageModeMemoryless = 3 };
typedef NSUInteger MTLTextureType;
enum { MTLTextureType1D = 0, MTLTextureType1DArray = 1, MTLTextureType2D = 2, MTLTextureType2DArray = 3, MTLTextureType2DMultisample = 4, MTLTextureTypeCube = 5, MTLTextureTypeCubeArray = 6, MTLTextureType3D = 7, MTLTextureType2DMultisampleArray = 8, MTLTextureTypeTextureBuffer = 9 };
typedef NSUInteger MTLLoadAction; enum { MTLLoadActionDontCare=0, MTLLoadActionLoad=1, MTLLoadActionClear=2 };
typedef NSUInteger MTLStoreAction; enum { MTLStoreActionDontCare=0, MTLStoreActionStore=1, MTLStoreActionMultisampleResolve=2, MTLStoreActionStoreAndMultisampleResolve=3, MTLStoreActionUnknown=4 };
typedef NSUInteger MTLPrimitiveType; enum { MTLPrimitiveTypePoint=0, MTLPrimitiveTypeLine=1, MTLPrimitiveTypeLineStrip=2, MTLPrimitiveTypeTriangle=3, MTLPrimitiveTypeTriangleStrip=4 };
typedef NSUInteger MTLCullMode; enum { MTLCullModeNone=0, MTLCullModeFront=1, MTLCullModeBack=2 };
typedef NSUInteger MTLWinding; enum { MTLWindingClockwise=0, MTLWindingCounterClockwise=1 };
typedef NSUInteger MTLTriangleFillMode; enum { MTLTriangleFillModeFill=0, MTLTriangleFillModeLines=1 };
typedef NSUInteger MTLIndexType; enum { MTLIndexTypeUInt16=0, MTLIndexTypeUInt32=1 };
typedef NSUInteger MTLVisibilityResultMode; enum { MTLVisibilityResultModeDisabled=0, MTLVisibilityResultModeBoolean=1, MTLVisibilityResultModeCounting=2 };
typedef NSUInteger MTLCompareFunction; enum { MTLCompareFunctionNever=0, MTLCompareFunctionLess=1, MTLCompareFunctionEqual=2, MTLCompareFunctionLessEqual=3, MTLCompareFunctionGreater=4, MTLCompareFunctionNotEqual=5, MTLCompareFunctionGreaterEqual=6, MTLCompareFunctionAlways=7 };
typedef NSUInteger MTLBlendFactor; enum { MTLBlendFactorZero=0, MTLBlendFactorOne=1, MTLBlendFactorSourceColor=2, MTLBlendFactorOneMinusSourceColor=3, MTLBlendFactorSourceAlpha=4, MTLBlendFactorOneMinusSourceAlpha=5, MTLBlendFactorDestinationColor=6, MTLBlendFactorOneMinusDestinationColor=7, MTLBlendFactorDestinationAlpha=8, MTLBlendFactorOneMinusDestinationAlpha=9, MTLBlendFactorSourceAlphaSaturated=10, MTLBlendFactorBlendColor=11, MTLBlendFactorOneMinusBlendColor=12, MTLBlendFactorBlendAlpha=13, MTLBlendFactorOneMinusBlendAlpha=14, MTLBlendFactorSource1Color=15, MTLBlendFactorOneMinusSource1Color=16, MTLBlendFactorSource1Alpha=17, MTLBlendFactorOneMinusSource1Alpha=18 };
typedef NSUInteger MTLBlendOperation; enum { MTLBlendOperationAdd=0, MTLBlendOperationSubtract=1, MTLBlendOperationReverseSubtract=2, MTLBlendOperationMin=3, MTLBlendOperationMax=4 };
typedef NSUInteger MTLColorWriteMask; enum { MTLColorWriteMaskNone=0, MTLColorWriteMaskRed=8, MTLColorWriteMaskGreen=4, MTLColorWriteMaskBlue=2, MTLColorWriteMaskAlpha=1, MTLColorWriteMaskAll=15 };
typedef NSUInteger MTLStencilOperation; enum { MTLStencilOperationKeep=0, MTLStencilOperationZero=1, MTLStencilOperationReplace=2, MTLStencilOperationIncrementClamp=3, MTLStencilOperationDecrementClamp=4, MTLStencilOperationInvert=5, MTLStencilOperationIncrementWrap=6, MTLStencilOperationDecrementWrap=7 };
typedef NSUInteger MTLDepthClipMode; enum { MTLDepthClipModeClip=0, MTLDepthClipModeClamp=1 };
typedef NSUInteger MTLSamplerMinMagFilter; enum { MTLSamplerMinMagFilterNearest=0, MTLSamplerMinMagFilterLinear=1 };
typedef NSUInteger MTLSamplerMipFilter; enum { MTLSamplerMipFilterNotMipmapped=0, MTLSamplerMipFilterNearest=1, MTLSamplerMipFilterLinear=2 };
typedef NSUInteger MTLSamplerAddressMode; enum { MTLSamplerAddressModeClampToEdge=0, MTLSamplerAddressModeMirrorClampToEdge=1, MTLSamplerAddressModeRepeat=2, MTLSamplerAddressModeMirrorRepeat=3, MTLSamplerAddressModeClampToZero=4, MTLSamplerAddressModeClampToBorderColor=5 };
typedef NSUInteger MTLSamplerBorderColor; enum { MTLSamplerBorderColorTransparentBlack=0, MTLSamplerBorderColorOpaqueBlack=1, MTLSamplerBorderColorOpaqueWhite=2 };
typedef NSUInteger MTLTextureUsage; enum { MTLTextureUsageUnknown=0, MTLTextureUsageShaderRead=1, MTLTextureUsageShaderWrite=2, MTLTextureUsageRenderTarget=4, MTLTextureUsagePixelFormatView=16 };
typedef NSUInteger MTLFunctionType; enum { MTLFunctionTypeVertex=1, MTLFunctionTypeFragment=2, MTLFunctionTypeKernel=3, MTLFunctionTypeVisible=5, MTLFunctionTypeIntersection=6, MTLFunctionTypeMesh=7, MTLFunctionTypeObject=8 };
typedef NSUInteger MTLCommandBufferStatus; enum { MTLCommandBufferStatusNotEnqueued=0, MTLCommandBufferStatusEnqueued=1, MTLCommandBufferStatusCommitted=2, MTLCommandBufferStatusScheduled=3, MTLCommandBufferStatusCompleted=4, MTLCommandBufferStatusError=5 };
typedef NSUInteger MTLPurgeableState; enum { MTLPurgeableStateKeepCurrent=1, MTLPurgeableStateNonVolatile=2, MTLPurgeableStateVolatile=3, MTLPurgeableStateEmpty=4 };
typedef NSUInteger MTLCPUCacheMode; enum { MTLCPUCacheModeDefaultCache=0, MTLCPUCacheModeWriteCombined=1 };
typedef NSUInteger MTLHazardTrackingMode; enum { MTLHazardTrackingModeDefault=0, MTLHazardTrackingModeUntracked=1, MTLHazardTrackingModeTracked=2 };
typedef NSUInteger MTLHeapType; enum { MTLHeapTypeAutomatic=0, MTLHeapTypePlacement=1, MTLHeapTypeSparse=2 };
typedef NSUInteger MTLResourceUsage; enum { MTLResourceUsageRead=1, MTLResourceUsageWrite=2, MTLResourceUsageSample=4 };
typedef NSUInteger MTLBarrierScope; enum { MTLBarrierScopeBuffers=1, MTLBarrierScopeTextures=2, MTLBarrierScopeRenderTargets=4 };
typedef NSUInteger MTLRenderStages; enum { MTLRenderStageVertex=1, MTLRenderStageFragment=2, MTLRenderStageTile=4, MTLRenderStageObject=8, MTLRenderStageMesh=16 };
typedef NSUInteger MTLDispatchType; enum { MTLDispatchTypeSerial=0, MTLDispatchTypeConcurrent=1 };
typedef NSUInteger MTLPatchType; enum { MTLPatchTypeNone=0, MTLPatchTypeTriangle=1, MTLPatchTypeQuad=2 };
typedef NSUInteger MTLVertexStepFunction; enum { MTLVertexStepFunctionConstant=0, MTLVertexStepFunctionPerVertex=1, MTLVertexStepFunctionPerInstance=2, MTLVertexStepFunctionPerPatch=3, MTLVertexStepFunctionPerPatchControlPoint=4 };
enum { MTLResourceCPUCacheModeShift=0, MTLResourceCPUCacheModeMask=15, MTLResourceStorageModeShift=4, MTLResourceStorageModeMask=240, MTLResourceStorageModeShared=0, MTLResourceStorageModeManaged=16, MTLResourceStorageModePrivate=32, MTLResourceStorageModeMemoryless=48, MTLResourceHazardTrackingModeShift=8, MTLResourceHazardTrackingModeMask=768 };
typedef struct { double red, green, blue, alpha; } MTLClearColor;
static inline MTLClearColor MTLClearColorMake(double r,double g,double b,double a){ MTLClearColor c; c.red=r;c.green=g;c.blue=b;c.alpha=a; return c; }
typedef struct { NSUInteger x, y, width, height; } MTLScissorRect;
typedef struct { double originX, originY, width, height, znear, zfar; } MTLViewport;
typedef struct { float x, y; } MTLSamplePosition;
static inline MTLSamplePosition MTLSamplePositionMake(float x,float y){ MTLSamplePosition p; p.x=x;p.y=y; return p; }
typedef struct { NSUInteger width, height, depth; } MTLSizeAndAlign;
typedef NSUInteger MTLVertexFormat; enum { MTLVertexFormatInvalid=0, MTLVertexFormatUChar=45, MTLVertexFormatUChar2=1, MTLVertexFormatUChar3=2, MTLVertexFormatUChar4=3, MTLVertexFormatChar=46, MTLVertexFormatChar2=4, MTLVertexFormatChar3=5, MTLVertexFormatChar4=6, MTLVertexFormatUCharNormalized=47, MTLVertexFormatUChar2Normalized=7, MTLVertexFormatUChar3Normalized=8, MTLVertexFormatUChar4Normalized=9, MTLVertexFormatCharNormalized=48, MTLVertexFormatChar2Normalized=10, MTLVertexFormatChar3Normalized=11, MTLVertexFormatChar4Normalized=12, MTLVertexFormatUShort=49, MTLVertexFormatUShort2=13, MTLVertexFormatUShort3=14, MTLVertexFormatUShort4=15, MTLVertexFormatShort=50, MTLVertexFormatShort2=16, MTLVertexFormatShort3=17, MTLVertexFormatShort4=18, MTLVertexFormatUShortNormalized=51, MTLVertexFormatUShort2Normalized=19, MTLVertexFormatUShort3Normalized=20, MTLVertexFormatUShort4Normalized=21, MTLVertexFormatShortNormalized=52, MTLVertexFormatShort2Normalized=22, MTLVertexFormatShort3Normalized=23, MTLVertexFormatShort4Normalized=24, MTLVertexFormatHalf=53, MTLVertexFormatHalf2=25, MTLVertexFormatHalf3=26, MTLVertexFormatHalf4=27, MTLVertexFormatFloat=28, MTLVertexFormatFloat2=29, MTLVertexFormatFloat3=30, MTLVertexFormatFloat4=31, MTLVertexFormatInt=32, MTLVertexFormatInt2=33, MTLVertexFormatInt3=34, MTLVertexFormatInt4=35, MTLVertexFormatUInt=36, MTLVertexFormatUInt2=37, MTLVertexFormatUInt3=38, MTLVertexFormatUInt4=39, MTLVertexFormatInt1010102Normalized=40, MTLVertexFormatUInt1010102Normalized=41, MTLVertexFormatUChar4Normalized_BGRA=42 };
typedef NSUInteger MTLDataType; enum { MTLDataTypeNone=0, MTLDataTypeStruct=1, MTLDataTypeArray=2, MTLDataTypeFloat=3, MTLDataTypeFloat2=4, MTLDataTypeFloat3=5, MTLDataTypeFloat4=6, MTLDataTypeFloat2x2=7, MTLDataTypeFloat2x3=8, MTLDataTypeFloat2x4=9, MTLDataTypeFloat3x2=10, MTLDataTypeFloat3x3=11, MTLDataTypeFloat3x4=12, MTLDataTypeFloat4x2=13, MTLDataTypeFloat4x3=14, MTLDataTypeFloat4x4=15, MTLDataTypeHalf=16, MTLDataTypeHalf2=17, MTLDataTypeHalf3=18, MTLDataTypeHalf4=19, MTLDataTypeHalf2x2=20, MTLDataTypeHalf2x3=21, MTLDataTypeHalf2x4=22, MTLDataTypeHalf3x2=23, MTLDataTypeHalf3x3=24, MTLDataTypeHalf3x4=25, MTLDataTypeHalf4x2=26, MTLDataTypeHalf4x3=27, MTLDataTypeHalf4x4=28, MTLDataTypeInt=29, MTLDataTypeInt2=30, MTLDataTypeInt3=31, MTLDataTypeInt4=32, MTLDataTypeUInt=33, MTLDataTypeUInt2=34, MTLDataTypeUInt3=35, MTLDataTypeUInt4=36, MTLDataTypeShort=37, MTLDataTypeShort2=38, MTLDataTypeShort3=39, MTLDataTypeShort4=40, MTLDataTypeUShort=41, MTLDataTypeUShort2=42, MTLDataTypeUShort3=43, MTLDataTypeUShort4=44, MTLDataTypeChar=45, MTLDataTypeChar2=46, MTLDataTypeChar3=47, MTLDataTypeChar4=48, MTLDataTypeUChar=49, MTLDataTypeUChar2=50, MTLDataTypeUChar3=51, MTLDataTypeUChar4=52, MTLDataTypeBool=53, MTLDataTypeBool2=54, MTLDataTypeBool3=55, MTLDataTypeBool4=56, MTLDataTypeTexture=58, MTLDataTypeSampler=59, MTLDataTypePointer=60, MTLDataTypeLong=81, MTLDataTypeLong2=82, MTLDataTypeLong3=83, MTLDataTypeLong4=84, MTLDataTypeULong=85, MTLDataTypeULong2=86, MTLDataTypeULong3=87, MTLDataTypeULong4=88, MTLDataTypeVisibleFunctionTable=115, MTLDataTypeIntersectionFunctionTable=116, MTLDataTypePrimitiveAccelerationStructure=117, MTLDataTypeInstanceAccelerationStructure=118, MTLDataTypeBFloat=121, MTLDataTypeBFloat2=122, MTLDataTypeBFloat3=123, MTLDataTypeBFloat4=124, MTLDataTypeTensor=140, MTLDataTypeDepthStencilState=139, MTLDataTypeComputePipeline=79, MTLDataTypeRenderPipeline=78, MTLDataTypeIndirectCommandBuffer=80, MTLDataTypeVoid=61 /* private runtime type code, not public SDK */ };
typedef NSUInteger MTLBindingType; enum { MTLBindingTypeBuffer=0, MTLBindingTypeThreadgroupMemory=1, MTLBindingTypeTexture=2, MTLBindingTypeSampler=3, MTLBindingTypeImageblockData=16, MTLBindingTypeImageblock=17, MTLBindingTypeVisibleFunctionTable=24, MTLBindingTypePrimitiveAccelerationStructure=25, MTLBindingTypeInstanceAccelerationStructure=26, MTLBindingTypeIntersectionFunctionTable=27, MTLBindingTypeObjectPayload=34, MTLBindingTypeTensor=37 };
typedef NSUInteger MTLBindingAccess; enum { MTLBindingAccessReadOnly=0, MTLBindingAccessReadWrite=1, MTLBindingAccessWriteOnly=2 };
typedef NSUInteger MTLArgumentType; enum { MTLArgumentTypeBuffer=0, MTLArgumentTypeThreadgroupMemory=1, MTLArgumentTypeTexture=2, MTLArgumentTypeSampler=3, MTLArgumentTypeImageblockData=16, MTLArgumentTypeImageblock=17, MTLArgumentTypeVisibleFunctionTable=24, MTLArgumentTypePrimitiveAccelerationStructure=25, MTLArgumentTypeInstanceAccelerationStructure=26, MTLArgumentTypeIntersectionFunctionTable=27 };
typedef NSUInteger MTLGPUFamily; enum { MTLGPUFamilyApple1=1001, MTLGPUFamilyApple2=1002, MTLGPUFamilyApple3=1003, MTLGPUFamilyApple4=1004, MTLGPUFamilyApple5=1005, MTLGPUFamilyApple6=1006, MTLGPUFamilyApple7=1007, MTLGPUFamilyApple8=1008, MTLGPUFamilyApple9=1009, MTLGPUFamilyMac1=2001, MTLGPUFamilyMac2=2002, MTLGPUFamilyCommon1=3001, MTLGPUFamilyCommon2=3002, MTLGPUFamilyCommon3=3003, MTLGPUFamilyMetal3=5001, MTLGPUFamilyMetal4=5002 };
typedef NSUInteger MTLTextureSwizzle; enum { MTLTextureSwizzleZero=0, MTLTextureSwizzleOne=1, MTLTextureSwizzleRed=2, MTLTextureSwizzleGreen=3, MTLTextureSwizzleBlue=4, MTLTextureSwizzleAlpha=5 };
typedef struct { MTLTextureSwizzle red, green, blue, alpha; } MTLTextureSwizzleChannels;
static inline MTLTextureSwizzleChannels MTLTextureSwizzleChannelsMake(MTLTextureSwizzle r,MTLTextureSwizzle g,MTLTextureSwizzle b,MTLTextureSwizzle a){ MTLTextureSwizzleChannels c; c.red=r;c.green=g;c.blue=b;c.alpha=a; return c; }
static const MTLTextureSwizzleChannels MTLTextureSwizzleChannelsDefault = { MTLTextureSwizzleRed, MTLTextureSwizzleGreen, MTLTextureSwizzleBlue, MTLTextureSwizzleAlpha };
typedef NSUInteger MTLArgumentBuffersTier; enum { MTLArgumentBuffersTier1=0, MTLArgumentBuffersTier2=1 };
typedef NSUInteger MTLReadWriteTextureTier; enum { MTLReadWriteTextureTierNone=0, MTLReadWriteTextureTier1=1, MTLReadWriteTextureTier2=2 };
typedef NSUInteger MTLBufferSparseTier; enum { MTLBufferSparseTierNone=0, MTLBufferSparseTier1=1 }; /* no Tier2 in SDK */
typedef NSUInteger MTLTextureSparseTier; enum { MTLTextureSparseTierNone=0, MTLTextureSparseTier1=1, MTLTextureSparseTier2=2 };
@interface MTLTextureDescriptor : NSObject
@property MTLPixelFormat pixelFormat; @property NSUInteger width; @property NSUInteger height; @property NSUInteger depth;
@property NSUInteger mipmapLevelCount; @property NSUInteger sampleCount; @property NSUInteger arrayLength;
@property MTLTextureType textureType; @property MTLStorageMode storageMode; @property MTLTextureUsage usage;
@property MTLCPUCacheMode cpuCacheMode; @property MTLHazardTrackingMode hazardTrackingMode;
@property BOOL allowGPUOptimizedContents; @property MTLTextureSwizzleChannels swizzle;
+ (instancetype)texture2DDescriptorWithPixelFormat:(MTLPixelFormat)pixelFormat width:(NSUInteger)width height:(NSUInteger)height mipmapped:(BOOL)mipmapped;
@end
@interface MTLStencilDescriptor : NSObject
@property MTLStencilOperation stencilFailureOperation; @property MTLStencilOperation depthFailureOperation;
@property MTLStencilOperation depthStencilPassOperation; @property MTLCompareFunction stencilCompareFunction;
@property uint32_t readMask; @property uint32_t writeMask;
@end
@interface MTLDepthStencilDescriptor : NSObject
@property MTLCompareFunction depthCompareFunction; @property (getter=isDepthWriteEnabled) BOOL depthWriteEnabled;
@property (strong) MTLStencilDescriptor *frontFaceStencil; @property (strong) MTLStencilDescriptor *backFaceStencil;
@property NSString *label;
@end
@protocol MTLResource <NSObject> @end
@protocol MTLAllocation <NSObject> @property (readonly) NSUInteger allocatedSize; @end
@protocol MTLComputePipelineState <NSObject> @end
@protocol MTLRenderPipelineState <NSObject> @end
@protocol MTLDepthStencilState <NSObject> @end
@protocol MTLSamplerState <NSObject> @end
@protocol MTLFunction <NSObject> @end
@protocol MTLLibrary <NSObject> - (id<MTLFunction>)newFunctionWithName:(NSString *)functionName; @end
@protocol MTLHeap <NSObject> @end
@protocol MTLEvent <NSObject> @end
@protocol MTLSharedEvent <MTLEvent> - (void)setSignaledValue:(unsigned long long)value; @property unsigned long long signaledValue; @end
@protocol MTLFence <NSObject> @end
@protocol MTLArgumentEncoder <NSObject> @end
@protocol MTLIndirectCommandBuffer <NSObject> @end
@protocol MTLVisibleFunctionTable <NSObject> @end
@protocol MTLIntersectionFunctionTable <NSObject> @end
@protocol MTLAccelerationStructure <NSObject> @end
@protocol MTLDrawable <NSObject> - (void)present; - (void)presentAtTime:(double)t; - (void)presentAfterMinimumDuration:(double)d; @property (readonly) double presentedTime; @end
@protocol MTLResidencySet <NSObject> @end
@protocol MTLComputeCommandEncoder <NSObject>
- (void)setComputePipelineState:(id<MTLComputePipelineState>)state;
- (void)setTexture:(id<MTLTexture>)texture atIndex:(NSUInteger)index;
- (void)setBuffer:(id<MTLBuffer>)buffer offset:(NSUInteger)offset atIndex:(NSUInteger)index;
- (void)setBytes:(const void *)bytes length:(NSUInteger)length atIndex:(NSUInteger)index;
- (void)dispatchThreadgroups:(MTLSize)threadgroupsPerGrid threadsPerThreadgroup:(MTLSize)threadsPerThreadgroup;
- (void)dispatchThreads:(MTLSize)threadsPerGrid threadsPerThreadgroup:(MTLSize)threadsPerThreadgroup;
- (void)endEncoding;
@end
@protocol MTLRenderCommandEncoder <NSObject> @end
@protocol MTLParallelRenderCommandEncoder <NSObject> @end
@interface MTLHeapDescriptor : NSObject
@property NSUInteger size; @property MTLStorageMode storageMode; @property MTLCPUCacheMode cpuCacheMode;
@property MTLHazardTrackingMode hazardTrackingMode; @property MTLHeapType type;
@end
@interface MTLFunctionConstant : NSObject @end
@interface MTLPointerType : NSObject @end
@interface MTLTextureReferenceType : NSObject @end
@interface MTLStructType : NSObject @end
@interface MTLArrayType : NSObject @end
@interface MTLType : NSObject @end
@interface NSObject (NMSharedEvent)
- (void)setSignaledValue:(unsigned long long)value;
@property unsigned long long signaledValue;
@end
@interface MTLStructMember : NSObject @end
@interface MTLArgument : NSObject @end
@protocol MTLBinding <NSObject> @property (readonly) NSString *name; @property (readonly) MTLBindingType type; @property (readonly) MTLBindingAccess access; @property (readonly) BOOL isActive; @property (readonly) NSUInteger index; @end
@interface MTLVertexAttribute : NSObject @end
@interface MTLAttribute : NSObject @end
@interface MTLRenderPipelineReflection : NSObject @end
@interface MTLComputePipelineReflection : NSObject @end
@protocol MTLBufferBinding <MTLBinding> @property (readonly) MTLStructType *bufferStructType; @property (readonly) NSUInteger bufferDataSize; @property (readonly) NSUInteger bufferAlignment; @property (readonly) MTLDataType bufferDataType; @property (readonly) MTLPointerType *bufferPointerType; @end
@protocol MTLTextureBinding <MTLBinding> @end
@protocol MTLThreadgroupBinding <MTLBinding> @end
@interface MTLStructType (NMExtra)
@property (readonly) NSArray *members;
@end
@interface MTLArrayType (NMExtra)
@property (readonly) MTLDataType elementType;
@property (readonly) MTLStructType *elementStructType;
@property (readonly) MTLArrayType *elementArrayType;
@property (readonly) NSUInteger arrayLength;
@property (readonly) NSUInteger stride;
@end
@interface MTLStructMember (NMExtra)
@property (readonly) NSString *name;
@property (readonly) NSUInteger offset;
@property (readonly) MTLDataType dataType;
@property (readonly) MTLStructType *structType;
@property (readonly) MTLArrayType *arrayType;
@end
@interface MTLFunctionReflection : NSObject @end
@interface MTLFunctionConstantValues : NSObject @end
@interface MTLArgumentDescriptor : NSObject @end
typedef NSUInteger MTLFunctionOptions;
@protocol MTLFunctionHandle <NSObject> @end
@interface MTLLinkedFunctions : NSObject @end
@interface MTLCompileOptions : NSObject @end
enum { MTLPixelFormatRGBA8Unorm=70, MTLPixelFormatRGBA8Unorm_sRGB=71, MTLPixelFormatBC1_RGBA=130, MTLPixelFormatBC1_RGBA_sRGB=131, MTLPixelFormatBC2_RGBA=132, MTLPixelFormatBC2_RGBA_sRGB=133, MTLPixelFormatBC3_RGBA=134, MTLPixelFormatBC3_RGBA_sRGB=135, MTLPixelFormatBC4_RUnorm=140, MTLPixelFormatBC4_RSnorm=141, MTLPixelFormatBC5_RGUnorm=142, MTLPixelFormatBC5_RGSnorm=143, MTLPixelFormatBC6H_RGBFloat=150, MTLPixelFormatBC6H_RGBUfloat=151, MTLPixelFormatBC7_RGBAUnorm=152, MTLPixelFormatBC7_RGBAUnorm_sRGB=153, MTLPixelFormatETC2_RGB8=180, MTLPixelFormatETC2_RGB8_sRGB=181, MTLPixelFormatETC2_RGB8A1=182, MTLPixelFormatETC2_RGB8A1_sRGB=183, MTLPixelFormatEAC_RGBA8=178, MTLPixelFormatEAC_RGBA8_sRGB=179, MTLPixelFormatEAC_R11Unorm=170, MTLPixelFormatEAC_R11Snorm=172, MTLPixelFormatEAC_RG11Unorm=174, MTLPixelFormatEAC_RG11Snorm=176, MTLPixelFormatASTC_4x4_LDR=204, MTLPixelFormatASTC_5x4_LDR=205, MTLPixelFormatASTC_5x5_LDR=206, MTLPixelFormatASTC_6x5_LDR=207, MTLPixelFormatASTC_6x6_LDR=208, MTLPixelFormatASTC_8x5_LDR=210, MTLPixelFormatASTC_8x6_LDR=211, MTLPixelFormatASTC_8x8_LDR=212, MTLPixelFormatASTC_10x5_LDR=213, MTLPixelFormatASTC_10x6_LDR=214, MTLPixelFormatASTC_10x8_LDR=215, MTLPixelFormatASTC_10x10_LDR=216, MTLPixelFormatASTC_12x10_LDR=217, MTLPixelFormatASTC_12x12_LDR=218, MTLPixelFormatASTC_4x4_sRGB=186, MTLPixelFormatASTC_5x4_sRGB=187, MTLPixelFormatASTC_5x5_sRGB=188, MTLPixelFormatASTC_6x5_sRGB=189, MTLPixelFormatASTC_6x6_sRGB=190, MTLPixelFormatASTC_8x5_sRGB=192, MTLPixelFormatASTC_8x6_sRGB=193, MTLPixelFormatASTC_8x8_sRGB=194, MTLPixelFormatASTC_10x5_sRGB=195, MTLPixelFormatASTC_10x6_sRGB=196, MTLPixelFormatASTC_10x8_sRGB=197, MTLPixelFormatASTC_10x10_sRGB=198, MTLPixelFormatASTC_12x10_sRGB=199, MTLPixelFormatASTC_12x12_sRGB=200, MTLPixelFormatASTC_4x4_HDR=222, MTLPixelFormatASTC_5x4_HDR=223, MTLPixelFormatASTC_5x5_HDR=224, MTLPixelFormatASTC_6x5_HDR=225, MTLPixelFormatASTC_6x6_HDR=226, MTLPixelFormatASTC_8x5_HDR=228, MTLPixelFormatASTC_8x6_HDR=229, MTLPixelFormatASTC_8x8_HDR=230, MTLPixelFormatASTC_10x5_HDR=231, MTLPixelFormatASTC_10x6_HDR=232, MTLPixelFormatASTC_10x8_HDR=233, MTLPixelFormatASTC_10x10_HDR=234, MTLPixelFormatASTC_12x10_HDR=235, MTLPixelFormatASTC_12x12_HDR=236, MTLPixelFormatDepth32Float=252, MTLPixelFormatStencil8=253, MTLPixelFormatDepth32Float_Stencil8=260, MTLPixelFormatX32_Stencil8=261 };
typedef void (^MTLSharedEventNotificationBlock)(id<MTLSharedEvent> sharedEvent, unsigned long long value);
typedef NSUInteger MTLLibraryType; enum { MTLLibraryTypeExecutable=0, MTLLibraryTypeDynamic=1 };
@protocol MTLDynamicLibrary <NSObject> @end
@protocol MTLBinaryArchive <NSObject> @end
@interface NSObject (NMClass)
+ (Class)class;
- (Class)class;
@end
typedef struct { MTLOrigin origin; MTLSize size; } MTLRegion;
static inline MTLRegion MTLRegionMake2D(NSUInteger x, NSUInteger y, NSUInteger w, NSUInteger h){ MTLRegion r; r.origin.x=x;r.origin.y=y;r.origin.z=0;r.size.width=w;r.size.height=h;r.size.depth=1; return r; }
static inline MTLRegion MTLRegionMake3D(NSUInteger x, NSUInteger y, NSUInteger z, NSUInteger w, NSUInteger h, NSUInteger d){ MTLRegion r; r.origin.x=x;r.origin.y=y;r.origin.z=z;r.size.width=w;r.size.height=h;r.size.depth=d; return r; }
@interface MTLRenderPassDescriptor : NSObject @end
@interface MTLComputePassDescriptor : NSObject @end
@interface MTLBlitPassDescriptor : NSObject @end
typedef void (^MTLCommandBufferHandler)(id<MTLCommandBuffer> commandBuffer);
typedef NSUInteger MTLCommandBufferErrorOption;
enum { MTLCommandBufferErrorOptionNone=0, MTLCommandBufferErrorOptionEncoderExecutionStatus=1 };
typedef struct { unsigned long long _impl; } MTLResourceID;
@interface MTLSharedTextureHandle : NSObject @end
@interface MTLSharedEventHandle : NSObject @end
typedef NSUInteger MTLTextureCompressionType; enum { MTLTextureCompressionTypeLossy=1, MTLTextureCompressionTypeLossless=0 };
@interface NSObject (NMBuffer)
@property (readonly) void *contents;
- (id)newBufferWithLength:(NSUInteger)length options:(MTLResourceOptions)options;
@end
typedef NSUInteger MTLBlitOption; enum { MTLBlitOptionNone=0, MTLBlitOptionDepthFromDepthStencil=1, MTLBlitOptionStencilFromDepthStencil=2, MTLBlitOptionRowLinearPVRTC=4 };
@interface MTLAccelerationStructureDescriptor : NSObject @end
@interface MTLHeapDescriptor (NMExtra)
@property MTLResourceOptions resourceOptions;
@end
@interface MTLLinkedFunctions (NMExtra)
@property (strong) NSArray *functions;
@property (strong) NSArray *binaryFunctions;
@property (strong) NSArray *privateFunctions;
@property (strong) NSDictionary *groups;
@end
@interface MTLFunctionConstant (NMExtra)
@property (readonly) NSUInteger index;
@property (readonly) NSString *name;
@property (readonly) MTLDataType type;
@property (readonly) BOOL required;
@end
@interface MTLCommandBufferDescriptor : NSObject @end
typedef MTLArgument *MTLAutoreleasedArgument;
typedef MTLComputePipelineReflection *MTLAutoreleasedComputePipelineReflection;
typedef MTLRenderPipelineReflection *MTLAutoreleasedRenderPipelineReflection;
typedef NSUInteger MTLPipelineOption; enum { MTLPipelineOptionNone=0, MTLPipelineOptionArgumentInfo=1, MTLPipelineOptionBufferTypeInfo=2, MTLPipelineOptionFailOnBinaryArchiveMiss=4 };
@interface MTLRenderPipelineDescriptor : NSObject @end
@interface MTLComputePipelineDescriptor : NSObject @end
@interface MTLSamplerDescriptor : NSObject @end
@interface MTLVertexDescriptor : NSObject @end
@interface MTLRenderPassColorAttachmentDescriptor : NSObject @end
@interface MTLRenderPassDepthAttachmentDescriptor : NSObject @end
@interface MTLRenderPassStencilAttachmentDescriptor : NSObject @end
@interface MTLIndirectCommandBufferDescriptor : NSObject @end
@interface MTLVisibleFunctionTableDescriptor : NSObject @end
@interface MTLIntersectionFunctionTableDescriptor : NSObject @end
@interface MTLBinaryArchiveDescriptor : NSObject @end
@interface MTLLibraryDescriptor : NSObject @end
@interface MTLFunctionDescriptor : NSObject @end
@interface MTLIntersectionFunctionDescriptor : NSObject @end
@interface MTLResidencySetDescriptor : NSObject @end
@interface MTLStitchedLibraryDescriptor : NSObject @end
@interface MTLArrayType (NMExtra2)
@property (readonly) MTLPointerType *elementPointerType;
@property (readonly) NSUInteger argumentIndexStride;
@end
@interface MTLPointerType (NMExtra)
@property (readonly) BOOL elementIsArgumentBuffer;
@property (readonly) MTLDataType elementType;
@property (readonly) NSUInteger alignment;
@property (readonly) NSUInteger dataSize;
@end
@interface MTLPointerType (NMExtra2)
@property (readonly) MTLStructType *elementStructType;
@property (readonly) MTLArrayType *elementArrayType;
@end
@interface MTLStructMember (NMExtra2)
@property (readonly) MTLPointerType *pointerType;
@property (readonly) NSUInteger argumentIndex;
@end
@interface MTLArgumentDescriptor (NMExtra)
@property MTLDataType dataType;
@property NSUInteger index;
@property MTLBindingAccess access;
@property NSUInteger arrayLength;
@property MTLTextureType textureType;
+ (instancetype)argumentDescriptor;
@end
typedef NSUInteger MTLLibraryError; enum { MTLLibraryErrorUnsupported=1, MTLLibraryErrorInternal=2, MTLLibraryErrorCompileFailure=3, MTLLibraryErrorCompileWarning=4, MTLLibraryErrorFunctionNotFound=5, MTLLibraryErrorFileNotFound=6 };
extern NSString * const MTLLibraryErrorDomain;
@interface MTLArgumentDescriptor (NMExtra2)
@property NSUInteger constantBlockAlignment;
@end
@interface NSObject (NMGPUResource)
@property (readonly) MTLResourceID gpuResourceID;
@end
@interface MTLFunctionDescriptor (NMExtra)
@property (copy) NSString *name;
@property (copy) NSString *specializedName;
@property (strong) MTLFunctionConstantValues *constantValues;
@property MTLFunctionOptions options;
@end
extern NSString * const MTLDynamicLibraryDomain;
typedef NSUInteger MTLDynamicLibraryError; enum { MTLDynamicLibraryErrorNone=0, MTLDynamicLibraryErrorInvalidFile=1, MTLDynamicLibraryErrorCompilationFailure=2, MTLDynamicLibraryErrorUnresolvedInstallName=3, MTLDynamicLibraryErrorDependencyLoadFailure=4, MTLDynamicLibraryErrorUnsupported=5 };
@interface MTLCompileOptions (NMExtra)
@property (strong) NSArray *libraries;
@property (copy) NSString *installName;
@property MTLLibraryType libraryType;
@property BOOL fastMathEnabled;
@end
@interface MTLVisibleFunctionTableDescriptor (NMExtra)
@property NSUInteger functionCount;
@end
@interface MTLIntersectionFunctionTableDescriptor (NMExtra)
@property NSUInteger functionCount;
@end
typedef NSUInteger MTLShaderValidation; enum { MTLShaderValidationDefault=0, MTLShaderValidationEnabled=1, MTLShaderValidationDisabled=2 };
@interface MTLSharedEventListener : NSObject
- (instancetype)initWithDispatchQueue:(dispatch_queue_t)dispatchQueue;
@property (readonly) dispatch_queue_t dispatchQueue;
@end
@interface MTLCommandBufferDescriptor (NMExtra)
@property BOOL retainedReferences;
@property MTLCommandBufferErrorOption errorOptions;
@end
@protocol MTLResourceStateCommandEncoder <NSObject> @end
@interface MTLRenderPassColorAttachmentDescriptorArray : NSObject
- (MTLRenderPassColorAttachmentDescriptor *)objectAtIndexedSubscript:(NSUInteger)index;
- (void)setObject:(MTLRenderPassColorAttachmentDescriptor *)obj atIndexedSubscript:(NSUInteger)index;
@end
@interface MTLRenderPassDescriptor (NMExtra)
@property (readonly) MTLRenderPassColorAttachmentDescriptorArray *colorAttachments;
@property (strong) MTLRenderPassDepthAttachmentDescriptor *depthAttachment;
@property (strong) MTLRenderPassStencilAttachmentDescriptor *stencilAttachment;
@property NSUInteger renderTargetWidth;
@property NSUInteger renderTargetHeight;
@property NSUInteger renderTargetArrayLength;
@property NSUInteger defaultRasterSampleCount;
@property NSUInteger tileWidth;
@property NSUInteger tileHeight;
+ (instancetype)renderPassDescriptor;
@end
@interface MTLComputePassDescriptor (NMExtra)
@property MTLDispatchType dispatchType;
+ (instancetype)computePassDescriptor;
@end
@interface MTLRenderPassColorAttachmentDescriptor (NMExtra)
@property (strong) id<MTLTexture> texture;
@property NSUInteger level;
@property NSUInteger slice;
@property NSUInteger depthPlane;
@property (strong) id<MTLTexture> resolveTexture;
@property NSUInteger resolveLevel;
@property NSUInteger resolveSlice;
@property NSUInteger resolveDepthPlane;
@property MTLLoadAction loadAction;
@property MTLStoreAction storeAction;
@property MTLClearColor clearColor;
@end
@interface MTLRenderPassDepthAttachmentDescriptor (NMExtra)
@property (strong) id<MTLTexture> texture;
@property MTLLoadAction loadAction;
@property MTLStoreAction storeAction;
@property double clearDepth;
@end
@interface MTLRenderPassStencilAttachmentDescriptor (NMExtra)
@property (strong) id<MTLTexture> texture;
@property MTLLoadAction loadAction;
@property MTLStoreAction storeAction;
@property uint32_t clearStencil;
@end
@interface MTLRenderPassDepthAttachmentDescriptor (NMExtra2)
@property NSUInteger level; @property NSUInteger slice; @property NSUInteger depthPlane;
@property (strong) id<MTLTexture> resolveTexture; @property NSUInteger resolveLevel; @property NSUInteger resolveSlice; @property NSUInteger resolveDepthPlane;
@property MTLStoreActionOptions storeActionOptions;
@end
@interface MTLRenderPassStencilAttachmentDescriptor (NMExtra2)
@property NSUInteger level; @property NSUInteger slice; @property NSUInteger depthPlane;
@end
typedef NSUInteger MTLStoreActionOptions; enum { MTLStoreActionOptionNone=0, MTLStoreActionOptionCustomSamplePositions=1 };
@interface MTLRenderPassStencilAttachmentDescriptor (NMExtra3)
@property (strong) id<MTLTexture> resolveTexture; @property NSUInteger resolveLevel; @property NSUInteger resolveSlice; @property NSUInteger resolveDepthPlane;
@property MTLStoreActionOptions storeActionOptions;
@end
@interface MTLRenderPassColorAttachmentDescriptor (NMExtra2)
@property MTLStoreActionOptions storeActionOptions;
@end
@interface MTLRenderPassDescriptor (NMExtra2)
@property (strong) id<MTLBuffer> visibilityResultBuffer;
@end
typedef struct { NSUInteger viewportArrayIndexOffset; NSUInteger renderTargetArrayIndexOffset; } MTLVertexAmplificationViewMapping;
#define MTLAttributeStrideStatic ((NSUInteger)-1) /* NSUIntegerMax */
typedef NSUInteger MTLSparsePageSize; enum { MTLSparsePageSize16=101, MTLSparsePageSize64=102, MTLSparsePageSize256=103 };
typedef NSUInteger MTLCounterSamplingPoint; enum { MTLCounterSamplingPointAtStageBoundary=0, MTLCounterSamplingPointAtDrawBoundary=1, MTLCounterSamplingPointAtDispatchBoundary=2, MTLCounterSamplingPointAtTileDispatchBoundary=3, MTLCounterSamplingPointAtBlitBoundary=4 };
typedef unsigned long long MTLTimestamp;
typedef void (^MTLNewLibraryCompletionHandler)(id<MTLLibrary> library, NSError *error);
typedef void (^MTLNewComputePipelineStateCompletionHandler)(id<MTLComputePipelineState> computePipelineState, NSError *error);
typedef void (^MTLNewComputePipelineStateWithReflectionCompletionHandler)(id<MTLComputePipelineState> computePipelineState, MTLComputePipelineReflection *reflection, NSError *error);
typedef void (^MTLNewRenderPipelineStateCompletionHandler)(id<MTLRenderPipelineState> renderPipelineState, NSError *error);
typedef void (^MTLNewRenderPipelineStateWithReflectionCompletionHandler)(id<MTLRenderPipelineState> renderPipelineState, MTLRenderPipelineReflection *reflection, NSError *error);
@interface MTLFunctionStitchingGraph : NSObject @end
@protocol MTLFunctionStitchingNode <NSObject> @end
@interface MTLFunctionStitchingFunctionNode : NSObject <MTLFunctionStitchingNode> @end
@interface MTLFunctionStitchingInputNode : NSObject <MTLFunctionStitchingNode> @end
@interface MTLResidencySetDescriptor (NMExtra)
@property (copy) NSString *label;
@property NSUInteger initialCapacity;
@end
@interface MTLStitchedLibraryDescriptor (NMExtra)
@property (strong) NSArray *functionGraphs;
@property (strong) NSArray *functions;
@end
@interface MTLFunctionDescriptor (NMExtra2)
+ (instancetype)functionDescriptor;
@end
@interface MTLFunctionStitchingGraph (NMExtra)
@property (copy) NSString *functionName;
@property (strong) NSArray *nodes;
@property (strong) NSArray *inputNodes;
@end
@interface MTLComputePipelineDescriptor (NMExtra)
@property (strong) id<MTLFunction> computeFunction;
@property (copy) NSString *label;
@property BOOL threadGroupSizeIsMultipleOfThreadExecutionWidth;
@property NSUInteger maxTotalThreadsPerThreadgroup;
@end
@interface MTLRenderPipelineColorAttachmentDescriptor : NSObject
@property MTLPixelFormat pixelFormat;
@property (getter=isBlendingEnabled) BOOL blendingEnabled;
@property MTLBlendFactor sourceRGBBlendFactor;
@property MTLBlendFactor destinationRGBBlendFactor;
@property MTLBlendOperation rgbBlendOperation;
@property MTLBlendFactor sourceAlphaBlendFactor;
@property MTLBlendFactor destinationAlphaBlendFactor;
@property MTLBlendOperation alphaBlendOperation;
@property MTLColorWriteMask writeMask;
@end
@interface MTLRenderPipelineColorAttachmentDescriptorArray : NSObject
- (MTLRenderPipelineColorAttachmentDescriptor *)objectAtIndexedSubscript:(NSUInteger)index;
- (void)setObject:(MTLRenderPipelineColorAttachmentDescriptor *)obj atIndexedSubscript:(NSUInteger)index;
@end
@interface MTLRenderPipelineDescriptor (NMExtra)
@property (strong) id<MTLFunction> vertexFunction;
@property (strong) id<MTLFunction> fragmentFunction;
@property (strong) MTLVertexDescriptor *vertexDescriptor;
@property (readonly) MTLRenderPipelineColorAttachmentDescriptorArray *colorAttachments;
@property MTLPixelFormat depthAttachmentPixelFormat;
@property MTLPixelFormat stencilAttachmentPixelFormat;
@property NSUInteger rasterSampleCount;
@property (getter=isAlphaToCoverageEnabled) BOOL alphaToCoverageEnabled;
@property (getter=isAlphaToOneEnabled) BOOL alphaToOneEnabled;
@property (getter=isRasterizationEnabled) BOOL rasterizationEnabled;
@property (copy) NSString *label;
@property (strong) MTLLinkedFunctions *vertexLinkedFunctions;
@property (strong) MTLLinkedFunctions *fragmentLinkedFunctions;
@end
@interface MTLComputePipelineDescriptor (NMExtra2)
@property (strong) NSArray *preloadedLibraries;
@property (strong) MTLLinkedFunctions *linkedFunctions;
@end
@interface MTLVertexAttributeDescriptor : NSObject
@property MTLVertexFormat format;
@property NSUInteger offset;
@property NSUInteger bufferIndex;
@end
@interface MTLVertexAttributeDescriptorArray : NSObject
- (MTLVertexAttributeDescriptor *)objectAtIndexedSubscript:(NSUInteger)index;
- (void)setObject:(MTLVertexAttributeDescriptor *)obj atIndexedSubscript:(NSUInteger)index;
@end
@interface MTLVertexBufferLayoutDescriptor : NSObject
@property NSUInteger stride;
@property MTLVertexStepFunction stepFunction;
@property NSUInteger stepRate;
@end
@interface MTLVertexBufferLayoutDescriptorArray : NSObject
- (MTLVertexBufferLayoutDescriptor *)objectAtIndexedSubscript:(NSUInteger)index;
- (void)setObject:(MTLVertexBufferLayoutDescriptor *)obj atIndexedSubscript:(NSUInteger)index;
@end
@interface MTLVertexDescriptor (NMExtra)
@property (readonly) MTLVertexAttributeDescriptorArray *attributes;
@property (readonly) MTLVertexBufferLayoutDescriptorArray *layouts;
+ (instancetype)vertexDescriptor;
- (void)reset;
@end
@interface MTLRenderPipelineDescriptor (NMExtra2)
@property (strong) NSArray *vertexPreloadedLibraries;
@property (strong) NSArray *fragmentPreloadedLibraries;
@end
typedef NSUInteger MTLPrimitiveTopologyClass; enum { MTLPrimitiveTopologyClassUnspecified=0, MTLPrimitiveTopologyClassPoint=1, MTLPrimitiveTopologyClassLine=2, MTLPrimitiveTopologyClassTriangle=3 };
@interface MTLRenderPipelineDescriptor (NMExtra3)
@property MTLPrimitiveTopologyClass inputPrimitiveTopology;
@property NSUInteger maxVertexAmplificationCount;
@end
@interface MTLSamplerDescriptor (NMExtra)
@property MTLSamplerMinMagFilter minFilter;
@property MTLSamplerMinMagFilter magFilter;
@property MTLSamplerMipFilter mipFilter;
@property NSUInteger maxAnisotropy;
@property MTLSamplerAddressMode sAddressMode;
@property MTLSamplerAddressMode tAddressMode;
@property MTLSamplerAddressMode rAddressMode;
@property MTLSamplerBorderColor borderColor;
@property BOOL normalizedCoordinates;
@property float lodMinClamp;
@property float lodMaxClamp;
@property BOOL lodAverage;
@property MTLCompareFunction compareFunction;
@property (copy) NSString *label;
@property BOOL supportArgumentBuffers;
@end
@interface MTLSharedEventHandle (NMExtra)
@property (readonly) NSString *label;
@end
@interface MTLArgument (NMExtra)
@property (readonly) MTLStructType *bufferStructType;
@property (readonly) NSUInteger bufferDataSize;
@property (readonly) NSUInteger bufferAlignment;
@property (readonly) NSString *name;
@property (readonly) MTLArgumentType type;
@property (readonly) NSUInteger index;
@property (readonly) MTLBindingAccess access;
@property (readonly) BOOL isActive;
@end
typedef NSUInteger MTLLanguageVersion; enum { MTLLanguageVersion1_0=0x10000, MTLLanguageVersion1_1=0x10001, MTLLanguageVersion1_2=0x10002, MTLLanguageVersion2_0=0x20000, MTLLanguageVersion2_1=0x20001, MTLLanguageVersion2_2=0x20002, MTLLanguageVersion2_3=0x20003, MTLLanguageVersion2_4=0x20004, MTLLanguageVersion3_0=0x30000, MTLLanguageVersion3_1=0x30001, MTLLanguageVersion3_2=0x30002, MTLLanguageVersion4_0=0x40000 };
typedef NSUInteger MTLLibraryOptimizationLevel; enum { MTLLibraryOptimizationLevelDefault=0, MTLLibraryOptimizationLevelSize=1 };
@interface MTLCompileOptions (NMExtra2)
@property MTLLanguageVersion languageVersion;
@property MTLLibraryOptimizationLevel optimizationLevel;
@property (strong) NSDictionary *preprocessorMacros;
@property BOOL preserveInvariance;
@property BOOL fastMathEnabled;
@end
@interface MTLFunctionStitchingGraph (NMExtra2)
@property (strong) id<MTLFunctionStitchingNode> outputNode;
@end
@interface MTLFunctionStitchingFunctionNode (NMExtra)
@property (copy) NSString *name;
@property (strong) NSArray *arguments;
@property (strong) NSArray *controlDependencies;
@end
@interface MTLFunctionStitchingInputNode (NMExtra)
@property NSUInteger argumentIndex;
@end
@interface MTLCompileOptions (NMExtra3)
@property NSUInteger maxTotalThreadsPerThreadgroup;
@end
