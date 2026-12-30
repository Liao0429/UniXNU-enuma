#!/usr/bin/env python3
"""Build a minimal arm64e macOS sysroot on Linux without an Apple SDK download.

Empirical basis (NAS, 2026-12-30):
- The decrypted IPSW OS image has no usr/include, no libSystem, and framework
  binaries are broken symlinks (they live only in the dyld shared cache), so
  it cannot serve as a sysroot by extraction.
- /opt/unixnu-linux CommandLineTools ld is cctools ld64-956.6 but built
  without tapi: it rejects .tbd files. ld64.lld-14 parses .tbd but emits
  cpusubtype ALL (not arm64e) and rejects arm64e ptrauth relocations.
- Route that links: generate stub *dylib binaries* (assembly `ret` exports)
  with ld64.lld-14, patch Mach-O cpusubtype to 2 (arm64e), then link real
  code with cctools ld64. Verified for dylib, ptrauth data, and executable.

Headers: symlink the existing xnu fakeroot headers (Availability, sys/, mach/,
os/, IOKit.framework, ...) and add small self-written libc/framework stub
headers sufficient for Meson configure probes. This is a configure/link
sysroot, not a replacement SDK: full NativeMetal compilation still needs
real Metal/Foundation API headers (or hand-written equivalents for the used
surface).

Usage: make-gpu-sysroot.py <sysroot-dir> <fakeroot-dir> [llvm-src-dir]
llvm-src-dir: official llvm-project checkout (sparse libcxx/include +
libcxxabi/include is enough); its headers are symlinked into
usr/include/c++/v1 and a generated __config_site is written there.
"""
import os
import struct
import subprocess
import sys
from pathlib import Path

CLT = Path("/opt/unixnu-linux/CommandLineTools/usr/bin")
CLANG = CLT / "clang"
LLD = "/usr/bin/ld64.lld-14"

# Broad libc/libSystem export surface for configure probes and Mesa link.
LIBSYSTEM_SYMBOLS = """printf fprintf sprintf snprintf vprintf vfprintf vsprintf vsnprintf
puts fputs putc putchar fputc fputc_unlocked fwrite fread fclose fopen fdopen freopen
fseek ftell fseeko ftello rewind fflush fgets fgetc ungetc feof ferror fileno
remove rename tmpfile setvbuf setbuf perror asprintf vasprintf dprintf vdprintf
getline getdelim open_memstream fmemopen
malloc calloc realloc free aligned_alloc posix_memalign malloc_size malloc_good_size
exit _exit abort atexit at_quick_exit quick_exit getenv setenv unsetenv putenv
system atoi atol atoll atof strtol strtoll strtoul strtoull strtod strtof strtold
rand srand random srandom arc4random arc4random_buf arc4random_uniform drand48
qsort bsearch abs labs llabs div ldiv lldiv mblen mbtowc wctomb mbstowcs wcstombs
realpath mktemp mkstemp mkdtemp getopt getopt_long getsubopt
memcpy memmove memset memcmp memchr memrchr memmem strlen strnlen strcpy strncpy
strlcpy strlcat strcat strncat strcmp strncmp strcasecmp strncasecmp strchr strrchr
strstr strcasestr strtok strtok_r strdup strndup strerror strerror_r strsignal
strcoll strxfrm strsep strspn strcspn strpbrk index rindex bcopy bzero bcmp
explicit_bzero memset_pattern8 timingsafe_bcmp
_NSGetExecutablePath __error __stack_chk_fail alloca err errx warn warnx flock
frexpf ldexpf getpwuid_r getpwnam_r host_statistics64 host_statistics host_info
mach_host_self mach_task_self memset_pattern16 mkstemps openlog closelog syslog
pthread_cond_timedwait_relative_np pthread_get_qos_class_np pthread_attr_set_qos_class_np
sched_yield setjmp longjmp sigsetjmp siglongjmp sscanf utime dispatch_get_global_queue
dispatch_source_create dispatch_source_set_event_handler_f dispatch_activate dispatch_after_f
dispatch_time dispatch_once_f dispatch_async_f dispatch_sync_f dispatch_semaphore_create
dispatch_semaphore_wait dispatch_semaphore_signal dispatch_retain dispatch_release
IOConnectMapMemory64 IOConnectUnmapMemory64 IOConnectMapMemory IOConnectUnmapMemory
sin cos tan asin acos atan atan2 sinh cosh tanh exp exp2 expm1 log log2 log10 log1p
pow sqrt cbrt hypot fabs floor ceil round trunc rint nearbyint fmod remainder
fmin fmax fdim copysign nextafter scalbn ldexp frexp modf isnan isinf finite
sinf cosf tanf asinf acosf atanf atan2f sinhf coshf tanhf expf exp2f logf log2f
log10f powf sqrtf cbrtf hypotf fabsf floorf ceilf roundf truncf fmodf fminf fmaxf
lrint llrint lround llround
open close read write pread pwrite lseek dup dup2 pipe pipe2 fcntl ioctl fsync
fdatasync ftruncate truncate access faccessat unlink unlinkat rmdir mkdir mkdirat
renameat link linkat symlink symlinkat readlink readlinkat chmod fchmod chown fchown
lchown stat fstat lstat statat fstatat utimensat futimens opendir readdir closedir
rewinddir dirfd scandir alphasort getcwd chdir fchdir umask mkfifo mknod
poll ppoll select pselect kevent kqueue epoll_create
socket socketpair bind listen accept accept4 connect send recv sendto recvfrom
sendmsg recvmsg shutdown setsockopt getsockopt getsockname getpeername
getaddrinfo freeaddrinfo getnameinfo gethostbyname inet_pton inet_ntop inet_addr
htons ntohs htonl ntohl
fork vfork execve execl execlp execv execvp posix_spawn posix_spawnp wait waitpid
wait4 kill raise signal sigaction sigemptyset sigfillset sigaddset sigdelset
sigismember sigprocmask pthread_sigmask sigsuspend alarm pause sleep usleep nanosleep
clock_gettime clock_getres gettimeofday time localtime localtime_r gmtime gmtime_r
mktime strftime strptime difftime ctime asctime tzset
getpid getppid getuid geteuid getgid getegid setuid setgid setsid getpgrp setpgid
getpgid tcgetpgrp tcsetpgrp isatty ttyname ptsname grantpt unlockpt posix_openpt
sysconf pathconf fpathconf confstr getpagesize gethostname getlogin getpwuid getpwnam
getgrgid getgrnam getuid getpass crypt
mmap munmap mprotect msync madvise mlock munlock posix_madvise shm_open shm_unlink
dlopen dlclose dlsym dlerror dladdr
pthread_create pthread_join pthread_detach pthread_exit pthread_self pthread_equal
pthread_cancel pthread_once pthread_key_create pthread_key_delete pthread_setspecific
pthread_getspecific pthread_mutex_init pthread_mutex_destroy pthread_mutex_lock
pthread_mutex_unlock pthread_mutex_trylock pthread_mutexattr_init pthread_mutexattr_destroy
pthread_mutexattr_settype pthread_cond_init pthread_cond_destroy pthread_cond_wait
pthread_cond_timedwait pthread_cond_signal pthread_cond_broadcast pthread_condattr_init
pthread_condattr_destroy pthread_rwlock_init pthread_rwlock_destroy pthread_rwlock_rdlock
pthread_rwlock_wrlock pthread_rwlock_unlock pthread_rwlock_tryrdlock pthread_rwlock_trywrlock
pthread_attr_init pthread_attr_destroy pthread_attr_setdetachstate pthread_attr_setstacksize
pthread_attr_getstacksize pthread_setcancelstate pthread_setcanceltype pthread_testcancel
pthread_kill pthread_sigmask pthread_getname_np pthread_setname_np pthread_main_np
pthread_threadid_np pthread_mach_thread_np pthread_from_mach_thread_np
sem_init sem_destroy sem_wait sem_post sem_trywait sem_open sem_close sem_unlink
dispatch_async dispatch_sync dispatch_once dispatch_queue_create dispatch_get_global_queue
dispatch_get_main_queue dispatch_release dispatch_retain dispatch_semaphore_create
dispatch_semaphore_wait dispatch_semaphore_signal dispatch_time dispatch_after
os_log os_log_create os_signpost_enabled
mach_absolute_time mach_timebase_info mach_task_self mach_thread_self task_info
thread_info vm_allocate vm_deallocate vm_protect mach_port_allocate mach_port_deallocate
mach_port_insert_right mach_msg bootstrap_look_up
sysctl sysctlbyname sysctlnametomib getprogname setprogname getprogname
__error __assert_rtn __stack_chk_fail __chk_fail __memcpy_chk __memset_chk
__strcpy_chk __strcat_chk __sprintf_chk __snprintf_chk __vsnprintf_chk
__printf_chk __fprintf_chk
objc_msgSend objc_msgSendSuper objc_retain objc_release objc_autorelease
objc_retainAutoreleasedReturnValue objc_storeStrong objc_loadWeakRetained
objc_alloc objc_allocWithZone objc_getClass objc_lookUpClass objc_getMetaClass
class_getName class_getSuperclass class_respondsToSelector sel_registerName sel_getName
method_getImplementation object_getClass object_setClass
CFRelease CFRetain CFGetTypeID CFStringCreateWithCString CFStringGetCString
CFArrayCreate CFDictionaryCreate CFNumberCreate CFBooleanGetValue CFRunLoopGetCurrent
CFRunLoopRun CFAllocatorGetDefault kCFAllocatorDefault
zlibVersion compress uncompress deflate inflate deflateInit_ inflateInit_
deflateEnd inflateEnd crc32 adler32 gzopen gzclose gzread gzwrite
regcomp regexec regfree regerror
iconv iconv_open iconv_close nl_langinfo setlocale localeconv
isalpha isdigit isalnum isspace isupper islower toupper tolower isprint ispunct
isxdigit iscntrl isgraph isblank iswalpha iswdigit towupper towlower
getentropy getrandom arc4random_stir
backtrace backtrace_symbols backtrace_symbols_fd
__cxa_atexit __cxa_finalize __cxa_throw __cxa_allocate_exception __cxa_free_exception
__cxa_begin_catch __cxa_end_catch __cxa_rethrow __gxx_personality_v0
_Znwm _Znam _ZdlPv _ZdaPv _ZdlPvm _ZdaPvm _ZSt9terminatev _ZSt20__throw_length_errorPKc
_ZSt20__throw_out_of_rangePKc _ZSt17__throw_bad_allocv _ZSt19__throw_logic_errorPKc
_ZSt16__throw_bad_castv _ZSt18__throw_bad_typeidv
_Unwind_Resume _Unwind_Backtrace _Unwind_GetIP _Unwind_GetCFA
dyld_stub_binder _tlv_bootstrap __dyld_register_func_for_add_image
__chkstk_darwin __availability_version_check _os_log_impl _os_log_fault_impl
""".split()

# Data symbols (quad storage) commonly referenced.
LIBSYSTEM_DATA = """__stack_chk_guard __progname environ optarg optind opterr optopt vm_page_size vm_kernel_page_size
stdin stdout stderr __stdinp __stdoutp __stderrp errno _DefaultRuneLocale
kCFAllocatorDefault kCFBooleanTrue kCFBooleanFalse kCFRunLoopDefaultMode
__objc_empty_cache _OBJC_CLASS_$_NSObject _OBJC_METACLASS_$_NSObject
""".split()

FRAMEWORKS = {
    # name: (private?, extra symbols)
    "IOKit": (False, "IOServiceGetMatchingService IOServiceMatching IOServiceOpen IOServiceClose IOConnectCallMethod IOConnectCallStructMethod IOConnectCallScalarMethod IOConnectMapMemory IOConnectUnmapMemory IOObjectRelease IOIteratorNext IORegistryEntryCreateCFProperty IORegistryEntryGetName IOServiceAddMatchingNotification IONotificationPortCreate IONotificationPortGetRunLoopSource IOConnectAddClient IOServiceRequestProbe IOConnectSetNotificationPort IOConnectRelease IOMasterPort kIOMasterPortDefault kIOMainPortDefault".split()),
    "CoreGraphics": (False, "CGMainDisplayID CGDisplayBounds CGColorSpaceCreateDeviceRGB CGContextFillRect CGColorSpaceCreateWithName CGColorSpaceRelease CGColorSpaceRetain kCGColorSpaceSRGB kCGColorSpaceDisplayP3 kCGColorSpaceExtendedLinearSRGB kCGColorSpaceLinearDisplayP3 kCGColorSpaceDCIP3 kCGColorSpaceITUR_709 kCGColorSpaceLinearITUR_2020 kCGColorSpaceITUR_2100_PQ kCGColorSpaceITUR_2100_HLG kCGColorSpaceAdobeRGB1998 kCGColorSpaceExtendedSRGB".split()),
    "Foundation": (False, "_OBJC_CLASS_$_NSString _OBJC_CLASS_$_NSArray _OBJC_CLASS_$_NSDictionary _OBJC_CLASS_$_NSNumber _OBJC_CLASS_$_NSData _OBJC_CLASS_$_NSError _OBJC_CLASS_$_NSBundle _OBJC_CLASS_$_NSProcessInfo _OBJC_CLASS_$_NSThread _OBJC_CLASS_$_NSLock _OBJC_CLASS_$_NSMutableArray _OBJC_CLASS_$_NSMutableDictionary _OBJC_CLASS_$_NSMutableString NSDefaultRunLoopMode NSLog NSStringFromClass".split()),
    "QuartzCore": (False, "_OBJC_CLASS_$_CALayer _OBJC_CLASS_$_CAMetalLayer _OBJC_CLASS_$_CATransaction _OBJC_CLASS_$_CAEDRMetadata".split()),
    "Metal": (False, "MTLCreateSystemDefaultDevice MTLCopyAllDevices _OBJC_CLASS_$_MTLDevice _OBJC_CLASS_$_MTLCommandQueue".split()),
    "IOSurface": (False, "IOSurfaceCreate IOSurfaceLock IOSurfaceUnlock IOSurfaceGetBaseAddress IOSurfaceGetWidth IOSurfaceGetHeight IOSurfaceGetBytesPerRow IOSurfaceGetAllocSize IOSurfaceGetPixelFormat IOSurfaceGetID IOSurfaceLookup IOSurfaceIncrementUseCount IOSurfaceDecrementUseCount".split()),
    "IOGPU": (True, "IOGPUCreateCommandQueue IOGPUNewCommandBuffer".split()),
    "CoreFoundation": (False, "CFDictionaryApplyFunction CFDictionaryGetTypeID CFDictionaryGetValue CFGetTypeID CFPropertyListCreateWithStream CFReadStreamClose CFReadStreamCreateWithFile CFReadStreamOpen CFRelease CFStringGetCString CFStringGetTypeID CFURLCreateFromFileSystemRepresentation".split()),  # absentd (2026-12-30)
}

FRAMEWORK_HEADERS = {
    "IOKit": {"IOKitLib.h": """#pragma once
#include <stdint.h>
#include <stddef.h>
#ifdef __cplusplus
extern "C" {
#endif
typedef unsigned int mach_port_t;
typedef mach_port_t io_object_t;
typedef io_object_t io_service_t;
typedef io_object_t io_connect_t;
typedef io_object_t io_iterator_t;
typedef int kern_return_t;
typedef kern_return_t IOReturn;
typedef struct __CFDictionary *CFMutableDictionaryRef;
typedef const struct __CFDictionary *CFDictionaryRef;
typedef const void *CFTypeRef;
#define kIOMainPortDefault ((mach_port_t)0)
#define kIOMasterPortDefault kIOMainPortDefault
#define kIOReturnSuccess 0
#define kIOReturnBadArgument 0xe00002c2
#define kIOReturnUnsupported 0xe00002c7
#define kIOReturnBusy 0xe00002d5
#define kIOReturnTimeout 0xe00002d6
#define kIOMapAnywhere 0x00000001
#define kIOMapCopybackCache 0x00000100
#define kIOMapWriteCombineCache 0x00000400
CFMutableDictionaryRef IOServiceMatching(const char *);
io_service_t IOServiceGetMatchingService(mach_port_t, CFDictionaryRef);
kern_return_t IOServiceOpen(io_service_t, mach_port_t, unsigned, io_connect_t *);
kern_return_t IOServiceClose(io_connect_t);
kern_return_t IOObjectRelease(io_object_t);
kern_return_t IOConnectCallStructMethod(io_connect_t, unsigned, const void *, size_t, void *, size_t *);
kern_return_t IOConnectCallScalarMethod(io_connect_t, unsigned, const uint64_t *, unsigned, uint64_t *, unsigned *);
kern_return_t IOConnectCallMethod(io_connect_t, unsigned, const uint64_t *, unsigned, const void *, size_t, uint64_t *, unsigned *, void *, size_t *);
kern_return_t IOConnectMapMemory(io_connect_t, unsigned, mach_port_t, unsigned long long *, unsigned long long *, unsigned);
kern_return_t IOConnectUnmapMemory(io_connect_t, unsigned, mach_port_t, unsigned long long);
kern_return_t IOConnectMapMemory64(io_connect_t, unsigned, mach_port_t, unsigned long long *, unsigned long long *, unsigned);
kern_return_t IOConnectUnmapMemory64(io_connect_t, unsigned, mach_port_t, unsigned long long);
kern_return_t IOConnectSetNotificationPort(io_connect_t, unsigned, mach_port_t, unsigned long long);
io_iterator_t IOServiceGetMatchingServices(mach_port_t, CFDictionaryRef, io_iterator_t *);
io_object_t IOIteratorNext(io_iterator_t);
kern_return_t IORegistryEntryGetName(io_object_t, char *);
CFTypeRef IORegistryEntryCreateCFProperty(io_object_t, const void *, const void *, unsigned);
mach_port_t mach_task_self(void);
#ifdef __cplusplus
}
#endif
"""},
    # Hand-written minimal ObjC framework surface for the exact API
    # wsi_common_metal_layer.m uses. Declarations only: at runtime the
    # real QuartzCore/Metal/Foundation frameworks provide these.
    # MTLPixelFormat values are the documented SDK enum values.
    "QuartzCore": {"CAMetalLayer.h": """#pragma once
#include <Foundation/Foundation.h>
#include <CoreGraphics/CoreGraphics.h>
#include <Metal/Metal.h>
@protocol CAMetalDrawable <NSObject>
@property (readonly) id<MTLTexture> texture;
@property (readonly) CAMetalLayer *layer;
@end
@interface CAEDRMetadata : NSObject
+ (instancetype)HDR10MetadataWithDisplayInfo:(NSData *)displayInfo
                                 contentInfo:(NSData *)contentInfo
                          opticalOutputScale:(float)opticalOutputScale;
@end
@interface CAMetalLayer : NSObject
@property CGRect bounds;
@property CGFloat contentsScale;
@property BOOL displaySyncEnabled;
@property (strong) id<MTLDevice> device;
@property (readonly) id<MTLDevice> preferredDevice;
@property BOOL allowsNextDrawableTimeout;
@property BOOL framebufferOnly;
@property NSUInteger maximumDrawableCount;
@property CGSize drawableSize;
@property BOOL opaque;
@property MTLPixelFormat pixelFormat;
@property CGColorSpaceRef colorspace;
@property BOOL wantsExtendedDynamicRangeContent;
@property (strong) CAEDRMetadata *EDRMetadata;
- (id<CAMetalDrawable>)nextDrawable;
@end
"""},
    "Metal": {"Metal.h": """#pragma once
#include <Foundation/Foundation.h>
typedef NSUInteger MTLPixelFormat;
/* Values verified 2026-12-30 vs apple/metal-cpp MTLPixelFormat.hpp
   (commit 8cdde68). Gaps are real: BC4=140, BC6H=150, EAC_RGBA8=178,
   ASTC sRGB=186.., LDR=204.., HDR=222.., Depth32Float_Stencil8=260.
   Do not renumber sequentially. */
enum {
  MTLPixelFormatInvalid = 0, MTLPixelFormatBGRA8Unorm = 80, MTLPixelFormatBGRA8Unorm_sRGB = 81, MTLPixelFormatRGB10A2Unorm = 90,
  MTLPixelFormatBGR10A2Unorm = 94, MTLPixelFormatRGBA16Float = 115, MTLPixelFormatBGRA10_XR = 552, MTLPixelFormatBGRA10_XR_sRGB = 553,
  MTLPixelFormatBGR10_XR = 554, MTLPixelFormatBGR10_XR_sRGB = 555, MTLPixelFormatRGBA8Unorm = 70, MTLPixelFormatRGBA8Unorm_sRGB = 71,
  MTLPixelFormatBC1_RGBA = 130, MTLPixelFormatBC1_RGBA_sRGB = 131, MTLPixelFormatBC2_RGBA = 132, MTLPixelFormatBC2_RGBA_sRGB = 133,
  MTLPixelFormatBC3_RGBA = 134, MTLPixelFormatBC3_RGBA_sRGB = 135, MTLPixelFormatBC4_RUnorm = 140, MTLPixelFormatBC4_RSnorm = 141,
  MTLPixelFormatBC5_RGUnorm = 142, MTLPixelFormatBC5_RGSnorm = 143, MTLPixelFormatBC6H_RGBFloat = 150, MTLPixelFormatBC6H_RGBUfloat = 151,
  MTLPixelFormatBC7_RGBAUnorm = 152, MTLPixelFormatBC7_RGBAUnorm_sRGB = 153, MTLPixelFormatETC2_RGB8 = 180, MTLPixelFormatETC2_RGB8_sRGB = 181,
  MTLPixelFormatETC2_RGB8A1 = 182, MTLPixelFormatETC2_RGB8A1_sRGB = 183, MTLPixelFormatEAC_RGBA8 = 178, MTLPixelFormatEAC_RGBA8_sRGB = 179,
  MTLPixelFormatEAC_R11Unorm = 170, MTLPixelFormatEAC_R11Snorm = 172, MTLPixelFormatEAC_RG11Unorm = 174, MTLPixelFormatEAC_RG11Snorm = 176,
  MTLPixelFormatASTC_4x4_LDR = 204, MTLPixelFormatASTC_5x4_LDR = 205, MTLPixelFormatASTC_5x5_LDR = 206, MTLPixelFormatASTC_6x5_LDR = 207,
  MTLPixelFormatASTC_6x6_LDR = 208, MTLPixelFormatASTC_8x5_LDR = 210, MTLPixelFormatASTC_8x6_LDR = 211, MTLPixelFormatASTC_8x8_LDR = 212,
  MTLPixelFormatASTC_10x5_LDR = 213, MTLPixelFormatASTC_10x6_LDR = 214, MTLPixelFormatASTC_10x8_LDR = 215, MTLPixelFormatASTC_10x10_LDR = 216,
  MTLPixelFormatASTC_12x10_LDR = 217, MTLPixelFormatASTC_12x12_LDR = 218, MTLPixelFormatASTC_4x4_sRGB = 186, MTLPixelFormatASTC_5x4_sRGB = 187,
  MTLPixelFormatASTC_5x5_sRGB = 188, MTLPixelFormatASTC_6x5_sRGB = 189, MTLPixelFormatASTC_6x6_sRGB = 190, MTLPixelFormatASTC_8x5_sRGB = 192,
  MTLPixelFormatASTC_8x6_sRGB = 193, MTLPixelFormatASTC_8x8_sRGB = 194, MTLPixelFormatASTC_10x5_sRGB = 195, MTLPixelFormatASTC_10x6_sRGB = 196,
  MTLPixelFormatASTC_10x8_sRGB = 197, MTLPixelFormatASTC_10x10_sRGB = 198, MTLPixelFormatASTC_12x10_sRGB = 199, MTLPixelFormatASTC_12x12_sRGB = 200,
  MTLPixelFormatASTC_4x4_HDR = 222, MTLPixelFormatASTC_5x4_HDR = 223, MTLPixelFormatASTC_5x5_HDR = 224, MTLPixelFormatASTC_6x5_HDR = 225,
  MTLPixelFormatASTC_6x6_HDR = 226, MTLPixelFormatASTC_8x5_HDR = 228, MTLPixelFormatASTC_8x6_HDR = 229, MTLPixelFormatASTC_8x8_HDR = 230,
  MTLPixelFormatASTC_10x5_HDR = 231, MTLPixelFormatASTC_10x6_HDR = 232, MTLPixelFormatASTC_10x8_HDR = 233, MTLPixelFormatASTC_10x10_HDR = 234,
  MTLPixelFormatASTC_12x10_HDR = 235, MTLPixelFormatASTC_12x12_HDR = 236, MTLPixelFormatDepth32Float = 252, MTLPixelFormatStencil8 = 253,
  MTLPixelFormatDepth32Float_Stencil8 = 260, MTLPixelFormatX32_Stencil8 = 261,
};
typedef NSUInteger MTLResourceOptions;
enum { MTLResourceStorageModeShared = 0 };
typedef struct { NSUInteger width, height, depth; } MTLSize;
typedef struct { NSUInteger x, y, z; } MTLOrigin;
static inline MTLSize MTLSizeMake(NSUInteger w, NSUInteger h, NSUInteger d) {
  MTLSize s; s.width = w; s.height = h; s.depth = d; return s;
}
static inline MTLOrigin MTLOriginMake(NSUInteger x, NSUInteger y, NSUInteger z) {
  MTLOrigin o; o.x = x; o.y = y; o.z = z; return o;
}
@protocol MTLTexture <NSObject> @end
@protocol MTLBuffer <NSObject> @end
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
- (void)endEncoding;
@end
@protocol CAMetalDrawable;
@protocol MTLCommandBuffer <NSObject>
- (id<MTLBlitCommandEncoder>)blitCommandEncoder;
- (void)presentDrawable:(id<CAMetalDrawable>)drawable;
- (void)commit;
@end
@protocol MTLCommandQueue <NSObject>
- (id<MTLCommandBuffer>)commandBuffer;
@end
@protocol MTLDevice <NSObject>
- (id<MTLCommandQueue>)newCommandQueue;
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
"""},
    "Foundation": {"Foundation.h": """#pragma once
#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <assert.h>
typedef long NSInteger;
typedef unsigned long NSUInteger;
typedef double CGFloat;
typedef signed char BOOL;
#define YES ((BOOL)1)
#define NO ((BOOL)0)
#ifndef nil
#define nil ((void *)0)
#endif
@protocol NSObject
- (instancetype)retain;
- (void)release;
- (instancetype)autorelease;
@end
@interface NSObject <NSObject> @end
@interface NSData : NSObject
+ (instancetype)dataWithBytesNoCopy:(void *)bytes
                             length:(NSUInteger)length
                       freeWhenDone:(BOOL)freeWhenDone;
@end
@interface NSString : NSObject @end
@interface NSArray : NSObject @end
@interface NSDictionary : NSObject @end
@interface NSNumber : NSObject @end
@interface NSError : NSObject @end
@interface NSBundle : NSObject @end
@interface NSProcessInfo : NSObject @end
@interface NSThread : NSObject @end
@interface NSLock : NSObject @end
@interface NSMutableArray : NSArray @end
@interface NSMutableDictionary : NSDictionary @end
@interface NSMutableString : NSString @end
"""},
    "CoreGraphics": {"CoreGraphics.h": """#pragma once
#include <Foundation/Foundation.h>
#include <CoreFoundation/CoreFoundation.h>
typedef struct { CGFloat x, y; } CGPoint;
typedef struct { CGFloat width, height; } CGSize;
typedef struct { CGPoint origin; CGSize size; } CGRect;
typedef struct CGColorSpace *CGColorSpaceRef;
typedef struct CGContext *CGContextRef;
typedef unsigned int CGDirectDisplayID;
#ifdef __cplusplus
extern "C" {
#endif
extern const CFStringRef kCGColorSpaceSRGB;
extern const CFStringRef kCGColorSpaceDisplayP3;
extern const CFStringRef kCGColorSpaceExtendedLinearSRGB;
extern const CFStringRef kCGColorSpaceLinearDisplayP3;
extern const CFStringRef kCGColorSpaceDCIP3;
extern const CFStringRef kCGColorSpaceITUR_709;
extern const CFStringRef kCGColorSpaceLinearITUR_2020;
extern const CFStringRef kCGColorSpaceITUR_2100_PQ;
extern const CFStringRef kCGColorSpaceITUR_2100_HLG;
extern const CFStringRef kCGColorSpaceAdobeRGB1998;
extern const CFStringRef kCGColorSpaceExtendedSRGB;
CGColorSpaceRef CGColorSpaceCreateWithName(CFStringRef name);
CGColorSpaceRef CGColorSpaceCreateDeviceRGB(void);
void CGColorSpaceRelease(CGColorSpaceRef space);
CGColorSpaceRef CGColorSpaceRetain(CGColorSpaceRef space);
CGDirectDisplayID CGMainDisplayID(void);
CGRect CGDisplayBounds(CGDirectDisplayID display);
void CGContextFillRect(CGContextRef context, CGRect rect);
#ifdef __cplusplus
}
#endif
"""},
    "CoreFoundation": {
        "CoreFoundation.h": "#pragma once\n#include <CoreFoundation/CFByteOrder.h>\ntypedef const void *CFTypeRef;\ntypedef struct __CFString *CFStringRef;\ntypedef struct __CFDictionary *CFMutableDictionaryRef;\ntypedef const struct __CFDictionary *CFDictionaryRef;\n#ifdef __cplusplus\nextern \"C\" {\n#endif\nvoid CFRelease(CFTypeRef); CFTypeRef CFRetain(CFTypeRef);\n#ifdef __cplusplus\n}\n#endif\n",
        "CFByteOrder.h": """#pragma once
#include <stdint.h>
static inline uint16_t CFSwapInt16HostToLittle(uint16_t x) { return x; }
static inline uint32_t CFSwapInt32HostToLittle(uint32_t x) { return x; }
static inline uint64_t CFSwapInt64HostToLittle(uint64_t x) { return x; }
static inline uint16_t CFSwapInt16LittleToHost(uint16_t x) { return x; }
static inline uint32_t CFSwapInt32LittleToHost(uint32_t x) { return x; }
static inline uint64_t CFSwapInt64LittleToHost(uint64_t x) { return x; }
static inline uint16_t CFSwapInt16HostToBig(uint16_t x) { return __builtin_bswap16(x); }
static inline uint32_t CFSwapInt32HostToBig(uint32_t x) { return __builtin_bswap32(x); }
static inline uint64_t CFSwapInt64HostToBig(uint64_t x) { return __builtin_bswap64(x); }
""",
    },
}


HEADERS = {
    "stdio.h": """#pragma once
#include <stddef.h>
#include <stdarg.h>
#ifdef __cplusplus
extern "C" {
#endif
typedef struct __sFILE FILE;
typedef long long fpos_t; typedef long ssize_t;
extern FILE *stdin, *stdout, *stderr;
#define EOF (-1)
#define SEEK_SET 0
#define SEEK_CUR 1
#define SEEK_END 2
#define BUFSIZ 1024
#define FILENAME_MAX 1024
int printf(const char *, ...); int fprintf(FILE *, const char *, ...);
int sprintf(char *, const char *, ...); int snprintf(char *, size_t, const char *, ...);
int vprintf(const char *, va_list); int vfprintf(FILE *, const char *, va_list);
int vsprintf(char *, const char *, va_list); int vsnprintf(char *, size_t, const char *, va_list);
int asprintf(char **, const char *, ...); int vasprintf(char **, const char *, va_list);
int dprintf(int, const char *, ...);
int puts(const char *); int fputs(const char *, FILE *); int putchar(int); int putc(int, FILE *);
int fputc(int, FILE *); int fputc_unlocked(int, FILE *);
size_t fwrite(const void *, size_t, size_t, FILE *); size_t fread(void *, size_t, size_t, FILE *);
FILE *fopen(const char *, const char *); FILE *fdopen(int, const char *);
FILE *freopen(const char *, const char *, FILE *); int fclose(FILE *);
int fseek(FILE *, long, int); long ftell(FILE *); int fseeko(FILE *, long long, int);
long long ftello(FILE *); void rewind(FILE *); int fflush(FILE *);
char *fgets(char *, int, FILE *); int fgetc(FILE *); int getc(FILE *); int getchar(void);
int ungetc(int, FILE *); int feof(FILE *); int ferror(FILE *); int fileno(FILE *);
int remove(const char *); int rename(const char *, const char *);
void perror(const char *); void setbuf(FILE *, char *); int setvbuf(FILE *, char *, int, size_t);
int scanf(const char *, ...); int fscanf(FILE *, const char *, ...); int sscanf(const char *, const char *, ...);
ssize_t getline(char **, size_t *, FILE *); ssize_t getdelim(char **, size_t *, int, FILE *);
FILE *tmpfile(void); char *tmpnam(char *);
FILE *open_memstream(char **, size_t *); FILE *fmemopen(void *, size_t, const char *);
int vasprintf(char **, const char *, va_list);
#ifdef __cplusplus
}
#endif
""",
    "stdlib.h": """#pragma once
#include <stddef.h>
#ifdef __cplusplus
extern "C" {
#endif
#define EXIT_SUCCESS 0
#define EXIT_FAILURE 1
#define RAND_MAX 2147483647
typedef struct { int quot, rem; } div_t;
typedef struct { long quot, rem; } ldiv_t;
typedef struct { long long quot, rem; } lldiv_t;
void *malloc(size_t); void *calloc(size_t, size_t); void *realloc(void *, size_t);
void free(void *); void *aligned_alloc(size_t, size_t); int posix_memalign(void **, size_t, size_t);
size_t malloc_size(const void *); size_t malloc_good_size(size_t);
void exit(int) __attribute__((noreturn)); void _Exit(int) __attribute__((noreturn));
void abort(void) __attribute__((noreturn)); int atexit(void (*)(void));
char *getenv(const char *); int setenv(const char *, const char *, int); int unsetenv(const char *);
int putenv(char *); int system(const char *);
int atoi(const char *); long atol(const char *); long long atoll(const char *); double atof(const char *);
long strtol(const char *, char **, int); long long strtoll(const char *, char **, int);
unsigned long strtoul(const char *, char **, int); unsigned long long strtoull(const char *, char **, int);
double strtod(const char *, char **); float strtof(const char *, char **);
int rand(void); void srand(unsigned); long random(void); void srandom(unsigned);
unsigned arc4random(void); void arc4random_buf(void *, size_t); unsigned arc4random_uniform(unsigned);
void qsort(void *, size_t, size_t, int (*)(const void *, const void *));
void *bsearch(const void *, const void *, size_t, size_t, int (*)(const void *, const void *));
int abs(int); long labs(long); long long llabs(long long);
div_t div(int, int); ldiv_t ldiv(long, long); lldiv_t lldiv(long long, long long);
char *realpath(const char *, char *); int mkstemp(char *); char *mkdtemp(char *);
extern char *optarg; extern int optind, opterr, optopt;
int getopt(int, char *const *, const char *);
const char *getprogname(void); void setprogname(const char *);
void *alloca(size_t);
int mkostemp(char *, int); int mkstemps(char *, int); int mkstemp(char *); char *mktemp(char *);
int grantpt(int); int unlockpt(int); char *ptsname(int);
int posix_openpt(int);
#ifdef __cplusplus
}
#endif
""",
    "string.h": """#pragma once
#include <stddef.h>
#ifdef __cplusplus
extern "C" {
#endif
void *memcpy(void *, const void *, size_t); void *memmove(void *, const void *, size_t);
void *memset(void *, int, size_t); int memcmp(const void *, const void *, size_t);
void *memchr(const void *, int, size_t); void *memrchr(const void *, int, size_t);
void *memmem(const void *, size_t, const void *, size_t);
size_t strlen(const char *); size_t strnlen(const char *, size_t);
char *strcpy(char *, const char *); char *strncpy(char *, const char *, size_t);
size_t strlcpy(char *, const char *, size_t); size_t strlcat(char *, const char *, size_t);
char *strcat(char *, const char *); char *strncat(char *, const char *, size_t);
int strcmp(const char *, const char *); int strncmp(const char *, const char *, size_t);
int strcasecmp(const char *, const char *); int strncasecmp(const char *, const char *, size_t);
char *strchr(const char *, int); char *strrchr(const char *, int);
char *strstr(const char *, const char *); char *strcasestr(const char *, const char *);
char *strtok(char *, const char *); char *strtok_r(char *, const char *, char **);
char *strdup(const char *); char *strndup(const char *, size_t);
char *strerror(int); int strerror_r(int, char *, size_t);
char *strsep(char **, const char *); size_t strspn(const char *, const char *);
size_t strcspn(const char *, const char *); char *strpbrk(const char *, const char *);
void bcopy(const void *, void *, size_t); void bzero(void *, size_t); int bcmp(const void *, const void *, size_t);
#ifdef __cplusplus
}
#endif
""",
    "strings.h": "#pragma once\n#include <string.h>\n",
    "math.h": """#pragma once
#define FP_NAN 1
#define FP_INFINITE 2
#define FP_ZERO 3
#define FP_SUBNORMAL 4
#define FP_NORMAL 5
#define FP_ILOGBNAN (-2147483647-1)
#define FP_ILOGB0 (-2147483647-1)
#define MATH_ERRNO 1
#define MATH_ERREXCEPT 2
#define math_errhandling 0
#ifdef __cplusplus
extern "C" {
#endif
#define M_PI 3.14159265358979323846
#define HUGE_VAL __builtin_huge_val()
#define NAN __builtin_nan("")
#define INFINITY __builtin_inf()
double sin(double), cos(double), tan(double), asin(double), acos(double), atan(double);
double atan2(double, double), sinh(double), cosh(double), tanh(double);
double exp(double), exp2(double), expm1(double), log(double), log2(double), log10(double), log1p(double);
double pow(double, double), sqrt(double), cbrt(double), hypot(double, double), fabs(double);
double floor(double), ceil(double), round(double), trunc(double), rint(double), nearbyint(double);
double fmod(double, double), remainder(double, double), fmin(double, double), fmax(double, double);
double fdim(double, double), copysign(double, double), nextafter(double, double);
double scalbn(double, int), ldexp(double, int), frexp(double, int *), modf(double, double *);
float sinf(float), cosf(float), tanf(float), asinf(float), acosf(float), atanf(float);
float atan2f(float, float), sinhf(float), coshf(float), tanhf(float);
float expf(float), exp2f(float), logf(float), log2f(float), log10f(float);
float powf(float, float), sqrtf(float), cbrtf(float), hypotf(float, float), fabsf(float);
float floorf(float), ceilf(float), roundf(float), truncf(float), fmodf(float, float);
float fminf(float, float), fmaxf(float, float);
long lrint(double); long long llrint(double); long lround(double); long long llround(double);
long lrintf(float); long long llrintf(float); long lroundf(float); long long llroundf(float);
long lrintl(long double); long long llrintl(long double);
double nearbyint(double); float nearbyintf(float);
double rint(double); float rintf(float);
double trunc(double); float truncf(float);
double remainder(double, double); float remainderf(float, float);
double remquo(double, double, int *); double nextafter(double, double);
double copysign(double, double); float copysignf(float, float);
double scalbn(double, int); double scalbln(double, long);
double logb(double); int ilogb(double); double significand(double);
double drem(double, double); double gamma(double); double lgamma(double); double tgamma(double);
double erf(double); double erfc(double); double j0(double); double j1(double); double y0(double); double y1(double);
#define M_E 2.7182818284590452354
#define M_LOG2E 1.4426950408889634074
#define M_LOG10E 0.43429448190325182765
#define M_LN2 0.69314718055994530942
#define M_LN10 2.30258509299404568402
#define M_PI 3.14159265358979323846
#define M_PI_2 1.57079632679489661923
#define M_PI_4 0.78539816339744830962
#define M_1_PI 0.31830988618379067154
#define M_2_PI 0.63661977236758134308
#define M_2_SQRTPI 1.12837916709551257390
#define M_SQRT2 1.41421356237309504880
#define M_SQRT1_2 0.70710678118654752440
#define HUGE_VAL __builtin_huge_val()
#define HUGE_VALF __builtin_huge_valf()
#define INFINITY __builtin_inf()
#define NAN __builtin_nan("")
#define fpclassify(x) __builtin_fpclassify(FP_NAN, FP_INFINITE, FP_NORMAL, FP_SUBNORMAL, FP_ZERO, x)
#define signbit(x) __builtin_signbit(x)
#define isgreater(x, y) __builtin_isgreater(x, y)
#define isgreaterequal(x, y) __builtin_isgreaterequal(x, y)
#define isless(x, y) __builtin_isless(x, y)
#define islessequal(x, y) __builtin_islessequal(x, y)
#define islessgreater(x, y) __builtin_islessgreater(x, y)
#define isunordered(x, y) __builtin_isunordered(x, y)
#define isnormal(x) __builtin_isnormal(x)
float nextafterf(float, float); float modff(float, float *);
double fma(double, double, double); float fmaf(float, float, float); long double fmal(long double, long double, long double);
double modf(double, double *); long double modfl(long double, long double *);
float frexpf(float, int *); double frexp(double, int *);
float ldexpf(float, int); double ldexp(double, int);
float fabsf(float); double fabs(double);
#define isnan(x) __builtin_isnan(x)
#define isinf(x) __builtin_isinf(x)
#define isfinite(x) __builtin_isfinite(x)
#ifdef __cplusplus
}
#endif
""",
    "pthread.h": """#pragma once
#include <stddef.h>
#include <time.h>
#include <sys/qos.h>
#ifdef __cplusplus
extern "C" {
#endif
typedef struct __pthread *pthread_t;
typedef long pthread_once_t;
typedef struct { long __sig; char __opaque[56]; } pthread_mutex_t;
typedef struct { long __sig; char __opaque[48]; } pthread_cond_t;
typedef struct { long __sig; char __opaque[192]; } pthread_rwlock_t;
typedef struct { long __sig; char __opaque[64]; } pthread_attr_t;
typedef struct { long __sig; char __opaque[16]; } pthread_mutexattr_t;
typedef struct { long __sig; char __opaque[16]; } pthread_condattr_t;
typedef unsigned long pthread_key_t;
#define PTHREAD_ONCE_INIT 0
#define PTHREAD_MUTEX_INITIALIZER {0}
#define PTHREAD_COND_INITIALIZER {0}
#define PTHREAD_RWLOCK_INITIALIZER {0}
#define PTHREAD_CREATE_JOINABLE 0
#define PTHREAD_CREATE_DETACHED 1
#define PTHREAD_MUTEX_NORMAL 0
#define PTHREAD_MUTEX_RECURSIVE 1
#define PTHREAD_MUTEX_ERRORCHECK 2
int pthread_create(pthread_t *, const pthread_attr_t *, void *(*)(void *), void *);
int pthread_join(pthread_t, void **); int pthread_detach(pthread_t);
void pthread_exit(void *) __attribute__((noreturn)); pthread_t pthread_self(void);
int pthread_equal(pthread_t, pthread_t); int pthread_cancel(pthread_t);
int pthread_once(pthread_once_t *, void (*)(void));
int pthread_key_create(pthread_key_t *, void (*)(void *)); int pthread_key_delete(pthread_key_t);
int pthread_setspecific(pthread_key_t, const void *); void *pthread_getspecific(pthread_key_t);
int pthread_mutex_init(pthread_mutex_t *, const pthread_mutexattr_t *);
int pthread_mutex_destroy(pthread_mutex_t *); int pthread_mutex_lock(pthread_mutex_t *);
int pthread_mutex_unlock(pthread_mutex_t *); int pthread_mutex_trylock(pthread_mutex_t *);
int pthread_mutexattr_init(pthread_mutexattr_t *); int pthread_mutexattr_destroy(pthread_mutexattr_t *);
int pthread_mutexattr_settype(pthread_mutexattr_t *, int);
int pthread_cond_init(pthread_cond_t *, const pthread_condattr_t *);
int pthread_cond_destroy(pthread_cond_t *); int pthread_cond_wait(pthread_cond_t *, pthread_mutex_t *);
int pthread_cond_timedwait(pthread_cond_t *, pthread_mutex_t *, const struct timespec *);
int pthread_cond_signal(pthread_cond_t *); int pthread_cond_broadcast(pthread_cond_t *);
int pthread_rwlock_init(pthread_rwlock_t *, const void *); int pthread_rwlock_destroy(pthread_rwlock_t *);
int pthread_rwlock_rdlock(pthread_rwlock_t *); int pthread_rwlock_wrlock(pthread_rwlock_t *);
int pthread_rwlock_unlock(pthread_rwlock_t *); int pthread_rwlock_tryrdlock(pthread_rwlock_t *);
int pthread_rwlock_trywrlock(pthread_rwlock_t *);
int pthread_attr_init(pthread_attr_t *); int pthread_attr_destroy(pthread_attr_t *);
int pthread_attr_setdetachstate(pthread_attr_t *, int); int pthread_attr_setstacksize(pthread_attr_t *, size_t);
int pthread_setname_np(const char *); int pthread_getname_np(pthread_t, char *, size_t);
int pthread_main_np(void);
int pthread_get_qos_class_np(pthread_t, qos_class_t *, int *);
int pthread_attr_set_qos_class_np(pthread_attr_t *, qos_class_t, int);
int pthread_attr_get_qos_class_np(const pthread_attr_t *, qos_class_t *, int *);
int pthread_set_qos_class_self_np(qos_class_t, int);
qos_class_t qos_class_self(void);
int pthread_condattr_init(pthread_condattr_t *); int pthread_condattr_destroy(pthread_condattr_t *);
typedef struct { long __sig; char __opaque[16]; } pthread_rwlockattr_t;
int pthread_rwlockattr_init(pthread_rwlockattr_t *); int pthread_rwlockattr_destroy(pthread_rwlockattr_t *);
int pthread_attr_getstacksize(const pthread_attr_t *, size_t *);
int pthread_attr_setstackaddr(pthread_attr_t *, void *);
int pthread_attr_getdetachstate(const pthread_attr_t *, int *);
int pthread_mutexattr_gettype(const pthread_mutexattr_t *, int *);
int pthread_mutexattr_setpshared(pthread_mutexattr_t *, int);
int pthread_condattr_setpshared(pthread_condattr_t *, int);
int pthread_cond_timedwait_relative_np(pthread_cond_t *, pthread_mutex_t *, const struct timespec *);
int sched_get_priority_max(int); int sched_get_priority_min(int);
#ifdef __cplusplus
}
#endif
""",
    "dlfcn.h": """#pragma once
#ifdef __cplusplus
extern "C" {
#endif
#define RTLD_LAZY 1
#define RTLD_NOW 2
#define RTLD_LOCAL 4
#define RTLD_GLOBAL 8
#define RTLD_DEFAULT ((void *)-2)
#define RTLD_NEXT ((void *)-1)
void *dlopen(const char *, int); int dlclose(void *); void *dlsym(void *, const char *);
char *dlerror(void);
typedef struct { const char *dli_fname; void *dli_fbase; const char *dli_sname; void *dli_saddr; } Dl_info;
int dladdr(const void *, Dl_info *);
#ifdef __cplusplus
}
#endif
""",
    "unistd.h": """#pragma once
#include <stddef.h>
#include <sys/types.h>
#ifdef __cplusplus
extern "C" {
#endif
#define STDIN_FILENO 0
#define STDOUT_FILENO 1
#define STDERR_FILENO 2
#define F_OK 0
#define X_OK 1
#define W_OK 2
#define R_OK 4
#define SEEK_SET 0
#define SEEK_CUR 1
#define SEEK_END 2
int close(int); ssize_t read(int, void *, size_t); ssize_t write(int, const void *, size_t);
ssize_t pread(int, void *, size_t, off_t); ssize_t pwrite(int, const void *, size_t, off_t);
off_t lseek(int, off_t, int); int dup(int); int dup2(int, int); int pipe(int[2]);
int access(const char *, int); int unlink(const char *); int rmdir(const char *);
int chdir(const char *); int fchdir(int); char *getcwd(char *, size_t);
pid_t fork(void); pid_t vfork(void); int execve(const char *, char *const *, char *const *);
int execl(const char *, const char *, ...); int execlp(const char *, const char *, ...);
int execv(const char *, char *const *); int execvp(const char *, char *const *);
void _exit(int) __attribute__((noreturn));
pid_t getpid(void); pid_t getppid(void); uid_t getuid(void); uid_t geteuid(void);
gid_t getgid(void); gid_t getegid(void); int setuid(uid_t); int setgid(gid_t);
pid_t setsid(void); int isatty(int); char *ttyname(int);
unsigned sleep(unsigned); int usleep(useconds_t); int pause(void); unsigned alarm(unsigned);
long sysconf(int); int getpagesize(void); int gethostname(char *, size_t);
int fsync(int); int ftruncate(int, off_t); int truncate(const char *, off_t);
int link(const char *, const char *); int symlink(const char *, const char *);
ssize_t readlink(const char *, char *, size_t);
extern char **environ;
#define _SC_PAGESIZE 29
#define _SC_NPROCESSORS_ONLN 58
#define _SC_PHYS_PAGES 200
#define _SC_GETPW_R_SIZE_MAX 70
#define _SC_GETGR_R_SIZE_MAX 71
#define _SC_LOGIN_NAME_MAX 72
#define _SC_TTY_NAME_MAX 73
#define _SC_HOST_NAME_MAX 74
#define _SC_CLK_TCK 3
#define _SC_OPEN_MAX 5
#define _SC_ARG_MAX 1
#define _SC_CHILD_MAX 2
#define _SC_STREAM_MAX 6
#define _SC_TZNAME_MAX 7
#define _SC_JOB_CONTROL 8
#define _SC_SAVED_IDS 9
#define _SC_VERSION 10
#define _SC_LINE_MAX 43
#define _SC_RE_DUP_MAX 44
#define _SC_ATEXIT_MAX 107
#define _SC_IOV_MAX 56
#define _SC_SEM_NSEMS_MAX 31
#define _SC_SEM_VALUE_MAX 32
#define _SC_MQ_OPEN_MAX 33
#define _SC_MQ_PRIO_MAX 34
#ifdef __cplusplus
}
#endif
""",
    "fcntl.h": """#pragma once
#include <stddef.h>
#include <sys/types.h>
#define AT_FDCWD (-2)
#define AT_EACCESS 0x0010
#define AT_SYMLINK_NOFOLLOW 0x0020
#define AT_SYMLINK_FOLLOW 0x0040
#define AT_REMOVEDIR 0x0080
#ifdef __cplusplus
extern "C" {
#endif
#define O_RDONLY 0
#define O_WRONLY 1
#define O_RDWR 2
#define O_CREAT 0x0200
#define O_TRUNC 0x0400
#define O_EXCL 0x0800
#define O_APPEND 0x0008
#define O_NONBLOCK 0x0004
#define O_CLOEXEC 0x1000000
#define O_DIRECTORY 0x100000
#define F_GETFD 1
#define F_SETFD 2
#define F_GETFL 3
#define F_SETFL 4
#define FD_CLOEXEC 1
#define O_SYNC 0x0080
#define O_DSYNC 0x0080
#define O_RSYNC 0x0080
#define O_NOFOLLOW 0x0100
#define O_SHLOCK 0x0010
#define O_EXLOCK 0x0020
#define O_ASYNC 0x0040
#define O_FSYNC 0x0080
#define O_NDELAY 0x0004
#define F_DUPFD 0
#define F_DUPFD_CLOEXEC 67
#define F_GETOWN 5
#define F_SETOWN 6
#define F_GETLK 7
#define F_SETLK 8
#define F_SETLKW 9
#define F_RDLCK 1
#define F_UNLCK 2
#define F_WRLCK 3
int open(const char *, int, ...); int openat(int, const char *, int, ...);
int fcntl(int, int, ...); int creat(const char *, mode_t);
#ifdef __cplusplus
}
#endif
""",
    "errno.h": """#pragma once
#ifdef __cplusplus
extern "C" {
#endif
extern int *__error(void);
#define errno (*__error())
#define EPERM 1
#define ENOENT 2
#define ESRCH 3
#define EINTR 4
#define EIO 5
#define ENXIO 6
#define E2BIG 7
#define ENOEXEC 8
#define EBADF 9
#define ECHILD 10
#define EDEADLK 11
#define ENOMEM 12
#define EACCES 13
#define EFAULT 14
#define EBUSY 16
#define EEXIST 17
#define EXDEV 18
#define ENODEV 19
#define ENOTDIR 20
#define EISDIR 21
#define EINVAL 22
#define ENFILE 23
#define EMFILE 24
#define ENOTTY 25
#define EFBIG 27
#define ENOSPC 28
#define ESPIPE 29
#define EROFS 30
#define EMLINK 31
#define EPIPE 32
#define EDOM 33
#define ERANGE 34
#define EAGAIN 35
#define EWOULDBLOCK 35
#define EINPROGRESS 36
#define EALREADY 37
#define ENOTSOCK 38
#define EDESTADDRREQ 39
#define EMSGSIZE 40
#define EPROTOTYPE 41
#define ENOPROTOOPT 42
#define EPROTONOSUPPORT 43
#define EAFNOSUPPORT 47
#define EADDRINUSE 48
#define EADDRNOTAVAIL 49
#define ENETDOWN 50
#define ENETUNREACH 51
#define ECONNABORTED 53
#define ECONNRESET 54
#define ENOBUFS 55
#define EISCONN 56
#define ENOTCONN 57
#define ETIMEDOUT 60
#define ECONNREFUSED 61
#define ELOOP 62
#define ENAMETOOLONG 63
#define ENOSYS 78
#define EOVERFLOW 84
#define EILSEQ 92
#define ENOTSUP 45
#define EOPNOTSUPP 45
#define ETIMEDOUT2 60
#define ELOOP2 62
#define EPROCLIM 67
#define EUSERS 68
#define EDQUOT 69
#define ESTALE 70
#define EREMOTE 71
#define EBADRPC 72
#define ERPCMISMATCH 73
#define EPROGUNAVAIL 74
#define EPROGMISMATCH 75
#define EPROCUNAVAIL 76
#define ENOLCK 77
#define EFTYPE 79
#define EAUTH 80
#define ENEEDAUTH 81
#define EPWROFF 82
#define EDEVERR 83
#define EBADEXEC 85
#define EBADARCH 86
#define ESHLIBVERS 87
#define EBADMACHO 88
#define ECANCELED 89
#define EIDRM 90
#define ENOMSG 91
#define EATTR 93
#define EBADMSG 94
#define EMULTIHOP 95
#define ENODATA 96
#define ENOLINK 97
#define ENOSR 98
#define ENOSTR 99
#define EPROTO 100
#define ETIME 101
#define EHOSTUNREACH 65
#define ENOTEMPTY 66
#define EOVERFLOW 84
#define ENOTSUP 45
#define EOPNOTSUPP 102
#ifdef __cplusplus
}
#endif
""",
    "time.h": """#pragma once
#include <stddef.h>
#include <sys/_types/_time_t.h>
#include <sys/_types/_clock_t.h>
#include <sys/_types/_timespec.h>
#include <sys/_types/_timeval.h>
typedef int clockid_t;
typedef void *timer_t;
#ifdef __cplusplus
extern "C" {
#endif
struct tm { int tm_sec, tm_min, tm_hour, tm_mday, tm_mon, tm_year, tm_wday, tm_yday, tm_isdst; long tm_gmtoff; const char *tm_zone; };
#define CLOCKS_PER_SEC 1000000
#define CLOCK_REALTIME 0
#define CLOCK_MONOTONIC 6
#define CLOCK_MONOTONIC_RAW 4
#define CLOCK_UPTIME_RAW 8
#define CLOCK_PROCESS_CPUTIME_ID 12
#define CLOCK_THREAD_CPUTIME_ID 16
time_t time(time_t *); double difftime(time_t, time_t); time_t mktime(struct tm *);
char *ctime(const time_t *); char *asctime(const struct tm *);
struct tm *localtime(const time_t *); struct tm *localtime_r(const time_t *, struct tm *);
struct tm *gmtime(const time_t *); struct tm *gmtime_r(const time_t *, struct tm *);
size_t strftime(char *, size_t, const char *, const struct tm *);
char *strptime(const char *, const char *, struct tm *);
int clock_gettime(int, struct timespec *); int clock_getres(int, struct timespec *);
int nanosleep(const struct timespec *, struct timespec *); clock_t clock(void);
unsigned long long clock_gettime_nsec_np(int);
void tzset(void); extern long timezone; extern int daylight; extern char *tzname[2];
#ifdef __cplusplus
}
#endif
""",
    "signal.h": """#pragma once
#include <sys/signal.h>
#include <stddef.h>
#ifdef __cplusplus
extern "C" {
#endif
int kill(pid_t, int); int raise(int);
void (*signal(int, void (*)(int)))(int);
int sigaction(int, const struct sigaction *, struct sigaction *);
int sigemptyset(sigset_t *); int sigfillset(sigset_t *);
int sigaddset(sigset_t *, int); int sigdelset(sigset_t *, int);
int sigismember(const sigset_t *, int);
int sigprocmask(int, const sigset_t *, sigset_t *);
int pthread_sigmask(int, const sigset_t *, sigset_t *);
int sigsuspend(const sigset_t *); int sigpending(sigset_t *);
int sigwait(const sigset_t *, int *);
#ifdef __cplusplus
}
#endif
""",
    "ctype.h": """#pragma once
#define _CTYPE_A 0x00000100
#define _CTYPE_C 0x00000200
#define _CTYPE_D 0x00000400
#define _CTYPE_G 0x00000800
#define _CTYPE_L 0x00001000
#define _CTYPE_P 0x00002000
#define _CTYPE_S 0x00004000
#define _CTYPE_U 0x00008000
#define _CTYPE_X 0x00010000
#define _CTYPE_B 0x00020000
#define _CTYPE_R 0x00040000
#define _CTYPE_I 0x00080000
#ifdef __cplusplus
extern "C" {
#endif
int isalpha(int), isdigit(int), isalnum(int), isspace(int), isupper(int), islower(int);
int toupper(int), tolower(int), isprint(int), ispunct(int), isxdigit(int), iscntrl(int);
int isgraph(int), isblank(int);
#ifdef __cplusplus
}
#endif
""",
    "assert.h": """#pragma once
#if !defined(__cplusplus) && !defined(static_assert)
#define static_assert _Static_assert
#endif
#ifdef NDEBUG
#define assert(x) ((void)0)
#else
#ifdef __cplusplus
extern "C" void __assert_rtn(const char *, const char *, int, const char *);
#else
void __assert_rtn(const char *, const char *, int, const char *);
#endif
#define assert(x) ((x) ? (void)0 : __assert_rtn(__func__, __FILE__, __LINE__, #x))
#endif
""",
    "setjmp.h": """#pragma once
typedef long jmp_buf[48]; typedef long sigjmp_buf[49];
#ifdef __cplusplus
extern "C" {
#endif
int setjmp(jmp_buf); void longjmp(jmp_buf, int) __attribute__((noreturn));
int sigsetjmp(sigjmp_buf, int); void siglongjmp(sigjmp_buf, int) __attribute__((noreturn));
#ifdef __cplusplus
}
#endif
""",
    "locale.h": """#pragma once
#ifdef __cplusplus
extern "C" {
#endif
#define LC_ALL 0
#define LC_COLLATE 1
#define LC_CTYPE 2
#define LC_MONETARY 3
#define LC_NUMERIC 4
#define LC_TIME 5
struct lconv { char *decimal_point, *thousands_sep, *grouping, *int_curr_symbol, *currency_symbol, *mon_decimal_point, *mon_thousands_sep, *mon_grouping, *positive_sign, *negative_sign; char int_frac_digits, frac_digits, p_cs_precedes, p_sep_by_space, n_cs_precedes, n_sep_by_space, p_sign_posn, n_sign_posn; };
char *setlocale(int, const char *); struct lconv *localeconv(void);
#ifdef __cplusplus
}
#endif
""",
    # wchar.h must satisfy libc++ <cwchar>/<wchar.h> wrappers: FILE/tm/
    # wint_t/mbstate_t/WEOF declared before their using-declarations, and
    # wchar_t is a C++ builtin (no typedef in C++). mbstate_t comes from
    # the fakeroot sys/_types/_mbstate_t.h to match __mbstate_t.h.
    "wchar.h": """#pragma once
#include <stddef.h>
#include <stdarg.h>
#include <stdio.h>
#include <time.h>
#include <sys/_types/_mbstate_t.h>
#ifndef __cplusplus
typedef int wchar_t;
#endif
typedef int wint_t;
#define WEOF ((wint_t)-1)
#define WCHAR_MIN (-2147483647-1)
#define WCHAR_MAX 2147483647
#ifdef __cplusplus
extern "C" {
#endif
wint_t btowc(int); int wctob(wint_t);
int mbsinit(const mbstate_t *);
size_t mbrlen(const char *, size_t, mbstate_t *);
size_t mbrtowc(wchar_t *, const char *, size_t, mbstate_t *);
size_t wcrtomb(char *, wchar_t, mbstate_t *);
size_t mbsrtowcs(wchar_t *, const char **, size_t, mbstate_t *);
size_t wcsrtombs(char *, const wchar_t **, size_t, mbstate_t *);
size_t mbstowcs(wchar_t *, const char *, size_t);
size_t wcstombs(char *, const wchar_t *, size_t);
int mbtowc(wchar_t *, const char *, size_t);
int wctomb(char *, wchar_t);
int mblen(const char *, size_t);
size_t wcslen(const wchar_t *); size_t wcsnlen(const wchar_t *, size_t);
wchar_t *wcscpy(wchar_t *, const wchar_t *); wchar_t *wcsncpy(wchar_t *, const wchar_t *, size_t);
wchar_t *wcscat(wchar_t *, const wchar_t *); wchar_t *wcsncat(wchar_t *, const wchar_t *, size_t);
int wcscmp(const wchar_t *, const wchar_t *); int wcsncmp(const wchar_t *, const wchar_t *, size_t);
int wcscoll(const wchar_t *, const wchar_t *);
size_t wcsxfrm(wchar_t *, const wchar_t *, size_t);
wchar_t *wcschr(const wchar_t *, wchar_t); wchar_t *wcsrchr(const wchar_t *, wchar_t);
wchar_t *wcspbrk(const wchar_t *, const wchar_t *); wchar_t *wcsstr(const wchar_t *, const wchar_t *);
wchar_t *wcstok(wchar_t *, const wchar_t *, wchar_t **);
size_t wcsspn(const wchar_t *, const wchar_t *); size_t wcscspn(const wchar_t *, const wchar_t *);
wchar_t *wmemchr(const wchar_t *, wchar_t, size_t);
int wmemcmp(const wchar_t *, const wchar_t *, size_t);
wchar_t *wmemcpy(wchar_t *, const wchar_t *, size_t);
wchar_t *wmemmove(wchar_t *, const wchar_t *, size_t);
wchar_t *wmemset(wchar_t *, wchar_t, size_t);
double wcstod(const wchar_t *, wchar_t **); float wcstof(const wchar_t *, wchar_t **);
long double wcstold(const wchar_t *, wchar_t **);
long wcstol(const wchar_t *, wchar_t **, int); unsigned long wcstoul(const wchar_t *, wchar_t **, int);
long long wcstoll(const wchar_t *, wchar_t **, int);
unsigned long long wcstoull(const wchar_t *, wchar_t **, int);
wint_t fgetwc(FILE *); wchar_t *fgetws(wchar_t *, int, FILE *);
wint_t fputwc(wchar_t, FILE *); int fputws(const wchar_t *, FILE *);
wint_t getwc(FILE *); wint_t getwchar(void);
wint_t putwc(wchar_t, FILE *); wint_t putwchar(wchar_t);
wint_t ungetwc(wint_t, FILE *);
int fwide(FILE *, int);
int fwprintf(FILE *, const wchar_t *, ...); int wprintf(const wchar_t *, ...);
int swprintf(wchar_t *, size_t, const wchar_t *, ...);
int vfwprintf(FILE *, const wchar_t *, va_list); int vwprintf(const wchar_t *, va_list);
int vswprintf(wchar_t *, size_t, const wchar_t *, va_list);
int fwscanf(FILE *, const wchar_t *, ...); int wscanf(const wchar_t *, ...);
int swscanf(const wchar_t *, const wchar_t *, ...);
int vfwscanf(FILE *, const wchar_t *, va_list); int vwscanf(const wchar_t *, va_list);
int vswscanf(const wchar_t *, const wchar_t *, va_list);
size_t wcsftime(wchar_t *, size_t, const wchar_t *, const struct tm *);
#ifdef __cplusplus
}
#endif
""",
    "inttypes.h": """#pragma once
#include <stdint.h>
#define PRId8 "d"
#define SCNd8 "d"
#define PRIi8 "d"
#define SCNi8 "d"
#define PRIu8 "u"
#define SCNu8 "u"
#define PRIo8 "o"
#define SCNo8 "o"
#define PRIx8 "x"
#define SCNx8 "x"
#define PRIX8 "X"
#define SCNX8 "X"
#define PRId16 "d"
#define SCNd16 "d"
#define PRIi16 "d"
#define SCNi16 "d"
#define PRIu16 "u"
#define SCNu16 "u"
#define PRIo16 "o"
#define SCNo16 "o"
#define PRIx16 "x"
#define SCNx16 "x"
#define PRIX16 "X"
#define SCNX16 "X"
#define PRId32 "d"
#define SCNd32 "d"
#define PRIi32 "d"
#define SCNi32 "d"
#define PRIu32 "u"
#define SCNu32 "u"
#define PRIo32 "o"
#define SCNo32 "o"
#define PRIx32 "x"
#define SCNx32 "x"
#define PRIX32 "X"
#define SCNX32 "X"
#define PRId64 "lld"
#define SCNd64 "lld"
#define PRIi64 "lld"
#define SCNi64 "lld"
#define PRIu64 "llu"
#define SCNu64 "llu"
#define PRIo64 "llo"
#define SCNo64 "llo"
#define PRIx64 "llx"
#define SCNx64 "llx"
#define PRIX64 "llX"
#define SCNX64 "llX"
#define PRIdPTR "ld"
#define SCNdPTR "ld"
#define PRIdMAX "lld"
#define SCNdMAX "lld"
#define PRIdFAST8 "d"
#define PRIdFAST16 "ld"
#define PRIdFAST32 "ld"
#define PRIdFAST64 "lld"
#define PRIdLEAST8 "d"
#define PRIdLEAST16 "d"
#define PRIdLEAST32 "d"
#define PRIdLEAST64 "lld"
#define PRIiPTR "ld"
#define SCNiPTR "ld"
#define PRIiMAX "lld"
#define SCNiMAX "lld"
#define PRIiFAST8 "d"
#define PRIiFAST16 "ld"
#define PRIiFAST32 "ld"
#define PRIiFAST64 "lld"
#define PRIiLEAST8 "d"
#define PRIiLEAST16 "d"
#define PRIiLEAST32 "d"
#define PRIiLEAST64 "lld"
#define PRIuPTR "lu"
#define SCNuPTR "lu"
#define PRIuMAX "llu"
#define SCNuMAX "llu"
#define PRIuFAST8 "u"
#define PRIuFAST16 "lu"
#define PRIuFAST32 "lu"
#define PRIuFAST64 "llu"
#define PRIuLEAST8 "u"
#define PRIuLEAST16 "u"
#define PRIuLEAST32 "u"
#define PRIuLEAST64 "llu"
#define PRIoPTR "lo"
#define SCNoPTR "lo"
#define PRIoMAX "llo"
#define SCNoMAX "llo"
#define PRIoFAST8 "o"
#define PRIoFAST16 "lo"
#define PRIoFAST32 "lo"
#define PRIoFAST64 "llo"
#define PRIoLEAST8 "o"
#define PRIoLEAST16 "o"
#define PRIoLEAST32 "o"
#define PRIoLEAST64 "llo"
#define PRIxPTR "lx"
#define SCNxPTR "lx"
#define PRIxMAX "llx"
#define SCNxMAX "llx"
#define PRIxFAST8 "x"
#define PRIxFAST16 "lx"
#define PRIxFAST32 "lx"
#define PRIxFAST64 "llx"
#define PRIxLEAST8 "x"
#define PRIxLEAST16 "x"
#define PRIxLEAST32 "x"
#define PRIxLEAST64 "llx"
#define PRIXPTR "lX"
#define SCNXPTR "lX"
#define PRIXMAX "llX"
#define SCNXMAX "llX"
#define PRIXFAST8 "X"
#define PRIXFAST16 "lX"
#define PRIXFAST32 "lX"
#define PRIXFAST64 "llX"
#define PRIXLEAST8 "X"
#define PRIXLEAST16 "X"
#define PRIXLEAST32 "X"
#define PRIXLEAST64 "llX"
typedef struct { intmax_t quot, rem; } imaxdiv_t;
#ifdef __cplusplus
extern "C" {
#endif
intmax_t imaxabs(intmax_t); imaxdiv_t imaxdiv(intmax_t, intmax_t);
intmax_t strtoimax(const char *, char **, int);
uintmax_t strtoumax(const char *, char **, int);
#ifdef __cplusplus
}
#endif
""",
    "limits.h": """#pragma once
#define CHAR_BIT 8
#define SCHAR_MIN (-128)
#define SCHAR_MAX 127
#define UCHAR_MAX 255
#define CHAR_MIN (-128)
#define CHAR_MAX 127
#define SHRT_MIN (-32768)
#define SHRT_MAX 32767
#define USHRT_MAX 65535
#define INT_MIN (-2147483647-1)
#define INT_MAX 2147483647
#define UINT_MAX 4294967295U
#define LONG_MIN (-9223372036854775807L-1)
#define LONG_MAX 9223372036854775807L
#define ULONG_MAX 18446744073709551615UL
#define LLONG_MIN (-9223372036854775807LL-1)
#define LLONG_MAX 9223372036854775807LL
#define ULLONG_MAX 18446744073709551615ULL
#define MB_LEN_MAX 6
#define PATH_MAX 1024
#define NAME_MAX 255
#define ARG_MAX 262144
#define OPEN_MAX 10240
#define PIPE_BUF 512
#define SSIZE_MAX LONG_MAX
""",
    "float.h": """#pragma once
#define FLT_RADIX 2
#define FLT_MANT_DIG 24
#define DBL_MANT_DIG 53
#define LDBL_MANT_DIG 53
#define FLT_DIG 6
#define DBL_DIG 15
#define LDBL_DIG 15
#define FLT_MIN_EXP (-125)
#define DBL_MIN_EXP (-1021)
#define FLT_MAX_EXP 128
#define DBL_MAX_EXP 1024
#define FLT_MAX 3.4028234663852886e+38F
#define DBL_MAX 1.7976931348623157e+308
#define LDBL_MAX DBL_MAX
#define FLT_MIN 1.1754943508222875e-38F
#define DBL_MIN 2.2250738585072014e-308
#define FLT_EPSILON 1.1920928955078125e-07F
#define DBL_EPSILON 2.2204460492503131e-16
""",
    "stdbool.h": "#pragma once\n#ifndef __cplusplus\n#define bool _Bool\n#define true 1\n#define false 0\n#endif\n#define __bool_true_false_are_defined 1\n",
    "semaphore.h": """#pragma once
#include <time.h>
typedef struct { long __opaque[4]; } sem_t;
#define SEM_FAILED ((sem_t *)0)
#ifdef __cplusplus
extern "C" {
#endif
int sem_init(sem_t *, int, unsigned); int sem_destroy(sem_t *);
int sem_wait(sem_t *); int sem_post(sem_t *); int sem_trywait(sem_t *);
sem_t *sem_open(const char *, int, ...); int sem_close(sem_t *); int sem_unlink(const char *);
#ifdef __cplusplus
}
#endif
""",
    "poll.h": """#pragma once
struct pollfd { int fd; short events; short revents; };
#define POLLIN 0x001
#define POLLOUT 0x004
#define POLLERR 0x008
#define POLLHUP 0x010
#define POLLNVAL 0x020
#ifdef __cplusplus
extern "C" {
#endif
int poll(struct pollfd *, unsigned long, int);
#ifdef __cplusplus
}
#endif
""",
    "regex.h": """#pragma once
#include <stddef.h>
typedef struct { long __opaque[8]; } regex_t;
typedef struct { long rm_so; long rm_eo; } regmatch_t;
#define REG_EXTENDED 1
#define REG_ICASE 2
#define REG_NOSUB 4
#define REG_NEWLINE 8
#define REG_BASIC 0
#define REG_NOMATCH 1
#define REG_BADPAT 2
#define REG_ECOLLATE 3
#define REG_ECTYPE 4
#define REG_EESCAPE 5
#define REG_ESUBREG 6
#define REG_EBRACK 7
#define REG_EPAREN 8
#define REG_EBRACE 9
#define REG_BADBR 10
#define REG_ERANGE 11
#define REG_ESPACE 12
#define REG_BADRPT 13
#define REG_EMPTY 14
#define REG_ASSERT 15
#define REG_INVARG 16
#define REG_ILLSEQ 17
#define REG_NOTBOL 1
#define REG_NOTEOL 2
#define REG_STARTEND 4
#ifdef __cplusplus
extern "C" {
#endif
int regcomp(regex_t *, const char *, int); int regexec(const regex_t *, const char *, size_t, regmatch_t *, int);
void regfree(regex_t *); size_t regerror(int, const regex_t *, char *, size_t);
#ifdef __cplusplus
}
#endif
""",

    "ftw.h": "#pragma once\n#include <sys/stat.h>\nstruct FTW { int base; int level; };\n#define FTW_F 0\n#define FTW_D 1\n#define FTW_DNR 2\n#define FTW_NS 3\n#define FTW_SL 4\n#define FTW_PHYS 1\n#define FTW_MOUNT 2\n#define FTW_DEPTH 4\n#define FTW_CHDIR 8\n#ifdef __cplusplus\nextern \"C\" {\n#endif\nint nftw(const char *, int (*)(const char *, const struct stat *, int, struct FTW *), int, int);\nint ftw(const char *, int (*)(const char *, const struct stat *, int), int);\n#ifdef __cplusplus\n}\n#endif\n",
    "err.h": "#pragma once\n#ifdef __cplusplus\nextern \"C\" {\n#endif\nvoid err(int, const char *, ...) __attribute__((noreturn));\nvoid errx(int, const char *, ...) __attribute__((noreturn));\nvoid warn(const char *, ...);\nvoid warnx(const char *, ...);\n#ifdef __cplusplus\n}\n#endif\n",
    "sched.h": "#pragma once\n#include <time.h>\nstruct sched_param { int sched_priority; };\n#define SCHED_OTHER 0\n#define SCHED_FIFO 1\n#define SCHED_RR 2\n#ifdef __cplusplus\nextern \"C\" {\n#endif\nint sched_yield(void);\nint sched_get_priority_max(int);\nint sched_get_priority_min(int);\n#ifdef __cplusplus\n}\n#endif\n",
    # xlocale/langinfo/wctype: libc++ __locale_dir/support/bsd_like.h
    # (Apple path) needs locale_t + *_l functions and nl_langinfo.
    "xlocale.h": """#pragma once
#include <stddef.h>
#include <locale.h>
#include <wchar.h>
#include <time.h>
typedef struct _xlocale *locale_t;
#define LC_ALL_MASK (1 << 0)
#define LC_COLLATE_MASK (1 << 1)
#define LC_CTYPE_MASK (1 << 2)
#define LC_MONETARY_MASK (1 << 3)
#define LC_NUMERIC_MASK (1 << 4)
#define LC_TIME_MASK (1 << 5)
#define LC_MESSAGES_MASK (1 << 6)
#ifdef __cplusplus
extern "C" {
#endif
locale_t newlocale(int, const char *, locale_t);
void freelocale(locale_t);
locale_t duplocale(locale_t);
locale_t uselocale(locale_t);
struct lconv *localeconv_l(locale_t);
double strtod_l(const char *, char **, locale_t);
float strtof_l(const char *, char **, locale_t);
long double strtold_l(const char *, char **, locale_t);
long strtol_l(const char *, char **, int, locale_t);
unsigned long strtoul_l(const char *, char **, int, locale_t);
long long strtoll_l(const char *, char **, int, locale_t);
unsigned long long strtoull_l(const char *, char **, int, locale_t);
int toupper_l(int, locale_t); int tolower_l(int, locale_t);
int isalpha_l(int, locale_t); int isdigit_l(int, locale_t); int isalnum_l(int, locale_t);
int isspace_l(int, locale_t); int isupper_l(int, locale_t); int islower_l(int, locale_t);
int isprint_l(int, locale_t); int ispunct_l(int, locale_t); int isxdigit_l(int, locale_t);
int iscntrl_l(int, locale_t); int isgraph_l(int, locale_t); int isblank_l(int, locale_t);
int strcoll_l(const char *, const char *, locale_t);
size_t strxfrm_l(char *, const char *, size_t, locale_t);
int wcscoll_l(const wchar_t *, const wchar_t *, locale_t);
size_t wcsxfrm_l(wchar_t *, const wchar_t *, size_t, locale_t);
size_t strftime_l(char *, size_t, const char *, const struct tm *, locale_t);
wint_t btowc_l(int, locale_t); int wctob_l(wint_t, locale_t);
size_t mbrtowc_l(wchar_t *, const char *, size_t, mbstate_t *, locale_t);
size_t wcrtomb_l(char *, wchar_t, mbstate_t *, locale_t);
size_t mbsrtowcs_l(wchar_t *, const char **, size_t, mbstate_t *, locale_t);
size_t wcsrtombs_l(char *, const wchar_t **, size_t, mbstate_t *, locale_t);
int snprintf_l(char *, size_t, locale_t, const char *, ...);
int asprintf_l(char **, locale_t, const char *, ...);
int vasprintf_l(char **, locale_t, const char *, va_list);
#ifdef __cplusplus
}
#endif
#define MB_CUR_MAX_L(loc) 4
""",
    "langinfo.h": """#pragma once
#include <xlocale.h>
typedef int nl_item;
#define CODESET 0
#define D_T_FMT 1
#define D_FMT 2
#define T_FMT 3
#define T_FMT_AMPM 4
#define AM_STR 5
#define PM_STR 6
#define DAY_1 7
#define DAY_2 8
#define DAY_3 9
#define DAY_4 10
#define DAY_5 11
#define DAY_6 12
#define DAY_7 13
#define ABDAY_1 14
#define ABDAY_2 15
#define ABDAY_3 16
#define ABDAY_4 17
#define ABDAY_5 18
#define ABDAY_6 19
#define ABDAY_7 20
#define MON_1 21
#define MON_2 22
#define MON_3 23
#define MON_4 24
#define MON_5 25
#define MON_6 26
#define MON_7 27
#define MON_8 28
#define MON_9 29
#define MON_10 30
#define MON_11 31
#define MON_12 32
#define ABMON_1 33
#define ABMON_2 34
#define ABMON_3 35
#define ABMON_4 36
#define ABMON_5 37
#define ABMON_6 38
#define ABMON_7 39
#define ABMON_8 40
#define ABMON_9 41
#define ABMON_10 42
#define ABMON_11 43
#define ABMON_12 44
#define RADIXCHAR 50
#define THOUSEP 51
#define YESEXPR 52
#define NOEXPR 53
#define CRNCYSTR 54
#ifdef __cplusplus
extern "C" {
#endif
char *nl_langinfo(nl_item);
char *nl_langinfo_l(nl_item, locale_t);
#ifdef __cplusplus
}
#endif
""",
    "wctype.h": """#pragma once
#include <wchar.h>
#include <xlocale.h>
typedef unsigned int wctype_t;
typedef int wctrans_t;
#ifdef __cplusplus
extern "C" {
#endif
int iswalnum(wint_t); int iswalpha(wint_t); int iswblank(wint_t); int iswcntrl(wint_t);
int iswdigit(wint_t); int iswgraph(wint_t); int iswlower(wint_t); int iswprint(wint_t);
int iswpunct(wint_t); int iswspace(wint_t); int iswupper(wint_t); int iswxdigit(wint_t);
int iswctype(wint_t, wctype_t); wctype_t wctype(const char *);
wint_t towlower(wint_t); wint_t towupper(wint_t);
wint_t towctrans(wint_t, wctrans_t); wctrans_t wctrans(const char *);
int iswalnum_l(wint_t, locale_t); int iswalpha_l(wint_t, locale_t); int iswblank_l(wint_t, locale_t);
int iswcntrl_l(wint_t, locale_t); int iswdigit_l(wint_t, locale_t); int iswgraph_l(wint_t, locale_t);
int iswlower_l(wint_t, locale_t); int iswprint_l(wint_t, locale_t); int iswpunct_l(wint_t, locale_t);
int iswspace_l(wint_t, locale_t); int iswupper_l(wint_t, locale_t); int iswxdigit_l(wint_t, locale_t);
int iswctype_l(wint_t, wctype_t, locale_t); wctype_t wctype_l(const char *, locale_t);
wint_t towlower_l(wint_t, locale_t); wint_t towupper_l(wint_t, locale_t);
#ifdef __cplusplus
}
#endif
""",
    "dirent.h": """#pragma once
#include <stddef.h>
#include <sys/types.h>
#define DT_UNKNOWN 0
#define DT_FIFO 1
#define DT_CHR 2
#define DT_DIR 4
#define DT_BLK 6
#define DT_REG 8
#define DT_LNK 10
#define DT_SOCK 12
#define DT_WHT 14
struct dirent { ino_t d_ino; unsigned short d_reclen; unsigned char d_type; unsigned char d_namlen; char d_name[1024]; };
typedef struct __dirstream DIR;
#ifdef __cplusplus
extern "C" {
#endif
DIR *opendir(const char *); DIR *fdopendir(int);
struct dirent *readdir(DIR *); int readdir_r(DIR *, struct dirent *, struct dirent **);
int closedir(DIR *); void rewinddir(DIR *); long telldir(DIR *); void seekdir(DIR *, long);
int dirfd(DIR *); int scandir(const char *, struct dirent ***, int (*)(const struct dirent *), int (*)(const struct dirent **, const struct dirent **));
int alphasort(const struct dirent **, const struct dirent **);
#ifdef __cplusplus
}
#endif
""",
    "syslog.h": """#pragma once
#define LOG_EMERG 0
#define LOG_ALERT 1
#define LOG_CRIT 2
#define LOG_ERR 3
#define LOG_WARNING 4
#define LOG_NOTICE 5
#define LOG_INFO 6
#define LOG_DEBUG 7
#define LOG_PID 0x01
#define LOG_CONS 0x02
#define LOG_NDELAY 0x08
#define LOG_DAEMON (3 << 3)
#define LOG_USER (1 << 3)
#ifdef __cplusplus
extern "C" {
#endif
void openlog(const char *, int, int); void closelog(void);
void syslog(int, const char *, ...); int setlogmask(int);
#ifdef __cplusplus
}
#endif
""",
    "mach/mach_host.h": """#pragma once
#include <mach/mach_types.h>
#include <mach/host_info.h>
#ifdef __cplusplus
extern "C" {
#endif
mach_port_t mach_host_self(void);
kern_return_t host_statistics(host_t, host_flavor_t, host_info_t, mach_msg_type_number_t *);
kern_return_t host_statistics64(host_t, host_flavor_t, host_info64_t, mach_msg_type_number_t *);
kern_return_t host_info(host_t, host_flavor_t, host_info_t, mach_msg_type_number_t *);
kern_return_t host_page_size(host_t, vm_size_t *);
#ifdef __cplusplus
}
#endif
""",
    "mach/mach.h": """#pragma once
#include <mach/mach_types.h>
#include <mach/mach_host.h>
#include <mach/mach_time.h>
#include <mach/mach_traps.h>
#include <mach/message.h>
""",
    "alloca.h": "#pragma once\n#include <stddef.h>\n#ifdef __cplusplus\nextern \"C\" {\n#endif\nvoid *alloca(size_t);\n#ifdef __cplusplus\n}\n#endif\n",
    "pwd.h": """#pragma once
#include <stddef.h>
#include <sys/types.h>
struct passwd { char *pw_name; char *pw_passwd; uid_t pw_uid; gid_t pw_gid; long pw_change; char *pw_class; char *pw_gecos; char *pw_dir; char *pw_shell; long pw_expire; int pw_fields; };
#ifdef __cplusplus
extern "C" {
#endif
struct passwd *getpwuid(uid_t); struct passwd *getpwnam(const char *);
int getpwuid_r(uid_t, struct passwd *, char *, size_t, struct passwd **);
int getpwnam_r(const char *, struct passwd *, char *, size_t, struct passwd **);
struct passwd *getpwent(void); void setpwent(void); void endpwent(void);
#ifdef __cplusplus
}
#endif
""",
    "mach/vm_page_size.h": """#pragma once
#include <mach/mach_types.h>
#ifdef __cplusplus
extern "C" {
#endif
extern vm_size_t vm_page_size;
extern vm_size_t vm_kernel_page_size;
#ifdef __cplusplus
}
#endif
#define PAGE_SIZE 16384
#define PAGE_MASK (PAGE_SIZE - 1)
#define PAGE_SHIFT 14
""",
    # dispatch: minimal libdispatch surface used by tu_knl_darwin.cc
    # (memory-pressure source + dispatch_after_f). Real libdispatch
    # ships in libSystem; declarations only, no blocks API.
    "dispatch/dispatch.h": """#pragma once
#include <stddef.h>
#include <stdint.h>
#include <sys/qos.h>
typedef struct dispatch_queue_s *dispatch_queue_t;
typedef struct dispatch_source_s *dispatch_source_t;
typedef struct dispatch_semaphore_s *dispatch_semaphore_t;
typedef struct dispatch_group_s *dispatch_group_t;
typedef const struct dispatch_source_type_s *dispatch_source_type_t;
typedef unsigned long dispatch_once_t;
typedef unsigned long long dispatch_time_t;
typedef void (*dispatch_function_t)(void *);
#define DISPATCH_TIME_NOW 0ULL
#define DISPATCH_TIME_FOREVER (~0ULL)
#define NSEC_PER_SEC 1000000000ULL
#define USEC_PER_SEC 1000000ULL
#define NSEC_PER_USEC 1000ULL
#define DISPATCH_QUEUE_PRIORITY_HIGH 2
#define DISPATCH_QUEUE_PRIORITY_DEFAULT 0
#define DISPATCH_QUEUE_PRIORITY_LOW (-2)
#define DISPATCH_QUEUE_PRIORITY_BACKGROUND (-32768)
#define DISPATCH_SOURCE_TYPE_MEMORYPRESSURE ((dispatch_source_type_t)0x1)
#define DISPATCH_MEMORYPRESSURE_NORMAL 0x01
#define DISPATCH_MEMORYPRESSURE_WARN 0x02
#define DISPATCH_MEMORYPRESSURE_CRITICAL 0x04
#ifdef __cplusplus
extern "C" {
#endif
dispatch_queue_t dispatch_get_global_queue(long, unsigned long);
dispatch_queue_t dispatch_get_main_queue(void);
dispatch_queue_t dispatch_queue_create(const char *, void *);
dispatch_time_t dispatch_time(dispatch_time_t, long long);
void dispatch_once_f(dispatch_once_t *, void *, dispatch_function_t);
void dispatch_async_f(dispatch_queue_t, void *, dispatch_function_t);
void dispatch_sync_f(dispatch_queue_t, void *, dispatch_function_t);
void dispatch_after_f(dispatch_time_t, dispatch_queue_t, void *, dispatch_function_t);
dispatch_source_t dispatch_source_create(dispatch_source_type_t, uintptr_t, unsigned long, dispatch_queue_t);
void dispatch_source_set_event_handler_f(dispatch_source_t, dispatch_function_t);
void dispatch_source_set_cancel_handler_f(dispatch_source_t, dispatch_function_t);
void dispatch_activate(dispatch_source_t);
void dispatch_resume(void *); void dispatch_suspend(void *);
void dispatch_source_cancel(dispatch_source_t);
unsigned long dispatch_source_get_data(dispatch_source_t);
dispatch_semaphore_t dispatch_semaphore_create(long);
long dispatch_semaphore_wait(dispatch_semaphore_t, dispatch_time_t);
long dispatch_semaphore_signal(dispatch_semaphore_t);
void dispatch_retain(void *); void dispatch_release(void *);
void dispatch_main(void);
#ifdef __cplusplus
}
#endif
""",
    "utime.h": """#pragma once
#include <time.h>
struct utimbuf { time_t actime; time_t modtime; };
#ifdef __cplusplus
extern "C" {
#endif
int utime(const char *, const struct utimbuf *);
#ifdef __cplusplus
}
#endif
""",
    "sys/qos.h": """#pragma once
typedef enum {
  QOS_CLASS_USER_INTERACTIVE = 0x21,
  QOS_CLASS_USER_INITIATED = 0x19,
  QOS_CLASS_DEFAULT = 0x15,
  QOS_CLASS_UTILITY = 0x11,
  QOS_CLASS_BACKGROUND = 0x09,
  QOS_CLASS_UNSPECIFIED = 0x00
} qos_class_t;
#define QOS_MIN_RELATIVE_PRIORITY (-15)
""",
    "zlib.h": """#pragma once
#include <stddef.h>
#define ZLIB_VERSION "1.3.1"
#define ZLIB_VERNUM 0x1310
#define Z_NULL 0
#define Z_NO_FLUSH 0
#define Z_PARTIAL_FLUSH 1
#define Z_SYNC_FLUSH 2
#define Z_FULL_FLUSH 3
#define Z_FINISH 4
#define Z_BLOCK 5
#define Z_OK 0
#define Z_STREAM_END 1
#define Z_NEED_DICT 2
#define Z_ERRNO (-1)
#define Z_STREAM_ERROR (-2)
#define Z_DATA_ERROR (-3)
#define Z_MEM_ERROR (-4)
#define Z_BUF_ERROR (-5)
#define Z_VERSION_ERROR (-6)
#define Z_NO_COMPRESSION 0
#define Z_BEST_SPEED 1
#define Z_BEST_COMPRESSION 9
#define Z_DEFAULT_COMPRESSION (-1)
#define Z_FILTERED 1
#define Z_HUFFMAN_ONLY 2
#define Z_RLE 3
#define Z_FIXED 4
#define Z_DEFAULT_STRATEGY 0
#define Z_BINARY 0
#define Z_TEXT 1
#define Z_ASCII 1
#define Z_UNKNOWN 2
#define Z_DEFLATED 8
#ifdef __cplusplus
extern "C" {
#endif
typedef unsigned char Byte; typedef unsigned char Bytef;
typedef unsigned int uInt; typedef unsigned int uIntf;
typedef unsigned long uLong; typedef unsigned long uLongf;
typedef void *voidpf; typedef void *voidp;
typedef struct z_stream_s {
  const Bytef *next_in; uInt avail_in; uLong total_in;
  Bytef *next_out; uInt avail_out; uLong total_out;
  char *msg; void *state;
  voidpf (*zalloc)(voidpf, uInt, uInt); void (*zfree)(voidpf, voidpf); voidpf opaque;
  int data_type; uLong adler; uLong reserved;
} z_stream;
typedef z_stream *z_streamp;
typedef struct gz_header_s {
  int text; uLong time; int xflags; int os;
  Bytef *extra; uInt extra_len; uInt extra_max;
  Bytef *name; uInt name_max; Bytef *comment; uInt comm_max;
  int hcrc; int done;
} gz_header;
typedef gz_header *gz_headerp;
typedef struct gzFile_s *gzFile;
const char *zlibVersion(void); unsigned long zlibCompileFlags(void);
uLong crc32(uLong, const Bytef *, uInt); uLong adler32(uLong, const Bytef *, uInt);
uLong crc32_combine(uLong, uLong, long); uLong adler32_combine(uLong, uLong, long);
int compress(Bytef *, uLongf *, const Bytef *, uLong);
int compress2(Bytef *, uLongf *, const Bytef *, uLong, int);
uLong compressBound(uLong);
int uncompress(Bytef *, uLongf *, const Bytef *, uLong);
int deflateInit_(z_streamp, int, const char *, int);
int deflateInit2_(z_streamp, int, int, int, int, int, const char *, int);
int deflate(z_streamp, int); int deflateEnd(z_streamp);
int deflateReset(z_streamp); int deflateParams(z_streamp, int, int);
int deflateBound(z_streamp, uLong); int deflateSetHeader(z_streamp, gz_headerp);
int inflateInit_(z_streamp, const char *, int);
int inflateInit2_(z_streamp, int, const char *, int);
int inflate(z_streamp, int); int inflateEnd(z_streamp);
int inflateReset(z_streamp); int inflateGetHeader(z_streamp, gz_headerp);
#define deflateInit(strm, level) deflateInit_((strm), (level), ZLIB_VERSION, (int)sizeof(z_stream))
#define deflateInit2(strm, level, method, windowBits, memLevel, strategy) deflateInit2_((strm), (level), (method), (windowBits), (memLevel), (strategy), ZLIB_VERSION, (int)sizeof(z_stream))
#define inflateInit(strm) inflateInit_((strm), ZLIB_VERSION, (int)sizeof(z_stream))
#define inflateInit2(strm, windowBits) inflateInit2_((strm), (windowBits), ZLIB_VERSION, (int)sizeof(z_stream))
gzFile gzopen(const char *, const char *); gzFile gzdopen(int, const char *);
int gzread(gzFile, void *, unsigned); int gzwrite(gzFile, const void *, unsigned);
int gzclose(gzFile); int gzclose_r(gzFile); int gzclose_w(gzFile);
int gzflush(gzFile, int); int gzseek(gzFile, long, int); long gztell(gzFile);
int gzeof(gzFile); int gzgetc(gzFile); int gzputc(gzFile, int);
char *gzgets(gzFile, char *, int); int gzputs(gzFile, const char *);
int gzprintf(gzFile, const char *, ...);
const char *gzerror(gzFile, int *); void gzclearerr(gzFile);
int gzsetparams(gzFile, int, int); int gzbuffer(gzFile, unsigned);
const char *zError(int);
#ifdef __cplusplus
}
#endif
""",
}


def stub_dylib(out: Path, install_name: str, symbols, data_symbols=()):
    """Generate an arm64e stub dylib binary exporting `symbols` as `ret`."""
    out.parent.mkdir(parents=True, exist_ok=True)
    asm = out.with_suffix(".s")
    lines = [".text"]
    def norm(s):
        # Entries are C/C++ symbol names; Mach-O adds one leading "_"
        # (printf->_printf, __error->___error, _Znwm->__Znwm,
        # _NSGetExecutablePath->__NSGetExecutablePath). Exceptions are
        # already-Mach-O names: dyld_stub_binder and _OBJC_* classes.
        if s == "dyld_stub_binder" or s.startswith("_OBJC"):
            return s
        return "_" + s
    seen = set()
    symbols = [s for s in symbols if not (norm(s) in seen or seen.add(norm(s)))]
    data_symbols = [s for s in data_symbols if norm(s) not in seen]
    for s in symbols:
        name = norm(s)
        lines.append(f".globl {name}\n{name}: ret")
    if data_symbols:
        lines.append(".data")
        for s in data_symbols:
            name = norm(s)
            lines.append(f".globl {name}\n{name}: .quad 0")
    asm.write_text("\n".join(lines) + "\n")
    obj = out.with_suffix(".o")
    subprocess.run([str(CLANG), "-target", "arm64e-apple-macos27.0", "-c",
                    str(asm), "-o", str(obj)], check=True)
    subprocess.run([LLD, "-dylib", "-arch", "arm64e", "-platform_version",
                    "macos", "27.0", "27.0", "-install_name", install_name,
                    "-compatibility_version", "1.0.0", "-current_version",
                    "1.0.0", "-o", str(out), str(obj)], check=True)
    # ld64.lld-14 emits cpusubtype ALL; cctools ld64 rejects that for arm64e.
    data = bytearray(out.read_bytes())
    struct.pack_into("<I", data, 8, 2)  # cpusubtype = arm64e
    out.write_bytes(bytes(data))
    asm.unlink(missing_ok=True)
    obj.unlink(missing_ok=True)


def main():
    sysroot = Path(sys.argv[1]).resolve()
    fakeroot = Path(sys.argv[2]).resolve() if len(sys.argv) > 2 else None
    llvm_src = Path(sys.argv[3]).resolve() if len(sys.argv) > 3 else None
    inc = sysroot / "usr/include"
    inc.mkdir(parents=True, exist_ok=True)
    # Link existing xnu fakeroot headers (open-source xnu surface).
    if fakeroot and (fakeroot / "usr/include").is_dir():
        for entry in sorted((fakeroot / "usr/include").iterdir()):
            dst = inc / entry.name
            if entry.name == "sys" and entry.is_dir():
                # real dir + per-entry links so we can add sys/_pthread/
                if dst.is_symlink():
                    dst.unlink()
                dst.mkdir(exist_ok=True)
                for sub in sorted(entry.iterdir()):
                    d2 = dst / sub.name
                    if not d2.exists() and not d2.is_symlink():
                        d2.symlink_to(sub)
            elif entry.name == "mach" and entry.is_dir():
                # real dir + per-entry links so we can add mach_host.h/mach.h
                if dst.is_symlink():
                    dst.unlink()
                dst.mkdir(exist_ok=True)
                for sub in sorted(entry.iterdir()):
                    d2 = dst / sub.name
                    if not d2.exists() and not d2.is_symlink():
                        d2.symlink_to(sub)
            elif not dst.exists() and not dst.is_symlink():
                dst.symlink_to(entry)
    # fakeroot sys/unistd.h includes <_types/_uint64_t.h>
    types_link = inc / "_types"
    if not types_link.exists() and not types_link.is_symlink():
        types_link.symlink_to("sys/_types")
    # fakeroot lacks _uint32_t.h/_uint64_t.h (sys/unistd.h includes them)
    for bits in (32, 64):
        stub = inc / f"sys/_types/_uint{bits}_t.h"
        if not stub.exists():
            stub.write_text(
                "#pragma once\n"
                f"typedef unsigned {'int' if bits == 32 else 'long long'} __uint{bits}_t;\n")
    (inc / "arpa").mkdir(exist_ok=True)
    (inc / "arpa/inet.h").write_text(
        "#pragma once\n#include <sys/types.h>\n#include <sys/_endian.h>\n"
        "#undef htons\n#undef ntohs\n#undef htonl\n#undef ntohl\n"
        "typedef unsigned short in_port_t;\nstruct in_addr;\n"
        "#ifdef __cplusplus\nextern \"C\" {\n#endif\n"
        "unsigned short htons(unsigned short); unsigned short ntohs(unsigned short);\n"
        "unsigned int htonl(unsigned int); unsigned int ntohl(unsigned int);\n"
        "int inet_pton(int, const char *, void *);\n"
        "const char *inet_ntop(int, const void *, char *, unsigned);\n"
        "unsigned int inet_addr(const char *); char *inet_ntoa(struct in_addr);\n"
        "int inet_aton(const char *, struct in_addr *);\n"
        "#ifdef __cplusplus\n}\n#endif\n")
    # fakeroot sys/_types.h includes <sys/_pthread/_pthread_types.h>, absent there
    pt = inc / "sys/_pthread"
    pt.mkdir(parents=True, exist_ok=True)
    for sub in ("_pthread_types.h", "_pthread_attr_t.h", "_pthread_condattr_t.h",
                "_pthread_cond_t.h", "_pthread_key_t.h", "_pthread_mutexattr_t.h",
                "_pthread_mutex_t.h", "_pthread_once_t.h", "_pthread_rwlockattr_t.h",
                "_pthread_rwlock_t.h", "_pthread_t.h"):
        (pt / sub).write_text("#pragma once\n#include <pthread.h>\n")
    mach_o = inc / "mach-o"
    clt_mach_o = Path("/opt/unixnu-linux/CommandLineTools/SDKs/MacOSX.sdk/usr/include/mach-o")
    if not mach_o.exists() and clt_mach_o.is_dir():
        mach_o.symlink_to(clt_mach_o)
    for name, text in HEADERS.items():
        target = inc / name
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.is_symlink():
            target.unlink()
        target.write_text(text)
    cxx = inc / "c++/v1"
    cxx.mkdir(parents=True, exist_ok=True)
    libcxx_inc = llvm_src / "libcxx/include" if llvm_src else None
    if libcxx_inc and libcxx_inc.is_dir():
        # Real libc++ headers from the official llvm-project checkout,
        # symlinked (not copied) so provenance stays auditable via
        # `git -C <llvm-src> rev-parse HEAD`. Skip build-system files.
        for entry in sorted(libcxx_inc.iterdir()):
            if entry.name in ("CMakeLists.txt", "__config_site.in"):
                continue
            dst = cxx / entry.name
            if dst.is_symlink() or dst.is_file():
                dst.unlink()
            elif dst.exists():
                continue
            dst.symlink_to(entry)
        libcxxabi_inc = llvm_src / "libcxxabi/include"
        if libcxxabi_inc.is_dir():
            for name in ("cxxabi.h", "__cxxabi_config.h"):
                src = libcxxabi_inc / name
                if src.is_file():
                    dst = cxx / name
                    if dst.is_symlink() or dst.is_file():
                        dst.unlink()
                    dst.symlink_to(src)
        # __config_site is normally generated by libc++ CMake from
        # __config_site.in; generate the Apple-ABI equivalent here:
        # ABI v1 / inline namespace __1 (matches shipped libc++.1.dylib
        # mangling), pthread API, no vendor availability annotations
        # (target is the newest macOS, nothing to gate), hardening off
        # so no __libcpp_verbose_abort link surface is introduced.
        (cxx / "__config_site").write_text(
            "#pragma once\n"
            "/* generated by make-gpu-sysroot.py from libcxx __config_site.in */\n"
            "#define _LIBCPP_ABI_VERSION 1\n"
            "#define _LIBCPP_ABI_NAMESPACE __1\n"
            "#define _LIBCPP_ABI_NAMESPACE_LEN 3\n"
            "#define _LIBCPP_ABI_FORCE_ITANIUM 0\n"
            "#define _LIBCPP_ABI_FORCE_MICROSOFT 0\n"
            "#define _LIBCPP_HAS_THREADS 1\n"
            "#define _LIBCPP_HAS_MONOTONIC_CLOCK 1\n"
            "#define _LIBCPP_HAS_MUSL_LIBC 0\n"
            "#define _LIBCPP_HAS_THREAD_API_PTHREAD 1\n"
            "#define _LIBCPP_HAS_THREAD_API_EXTERNAL 0\n"
            "#define _LIBCPP_HAS_THREAD_API_WIN32 0\n"
            "#define _LIBCPP_HAS_THREAD_API_C11 0\n"
            "#define _LIBCPP_HAS_VENDOR_AVAILABILITY_ANNOTATIONS 0\n"
            "#define _LIBCPP_HAS_FILESYSTEM 1\n"
            "#define _LIBCPP_HAS_RANDOM_DEVICE 1\n"
            "#define _LIBCPP_HAS_LOCALIZATION 1\n"
            "#define _LIBCPP_HAS_UNICODE 1\n"
            "#define _LIBCPP_HAS_WIDE_CHARACTERS 1\n"
            "#define _LIBCPP_HAS_TIME_ZONE_DATABASE 0\n"
            "#define _LIBCPP_INSTRUMENTED_WITH_ASAN 0\n"
            "#define _LIBCPP_HARDENING_MODE_DEFAULT _LIBCPP_HARDENING_MODE_NONE\n"
            "#define _LIBCPP_ASSERTION_SEMANTIC_DEFAULT _LIBCPP_ASSERTION_SEMANTIC_IGNORE\n"
            "#define _LIBCPP_LIBC_PICOLIBC 0\n"
            "#define _LIBCPP_LIBC_NEWLIB 0\n"
            "#define _LIBCPP_LIBC_LLVM_LIBC 0\n")
        # Second CMake-generated header: __assert includes
        # <__assertion_handler> (upstream copies a vendor file via
        # LIBCXX_ASSERTION_HANDLER_FILE). Equivalent default handler
        # routing to __libcpp_verbose_abort; with hardening NONE it is
        # never expanded into a link dependency.
        (cxx / "__assertion_handler").write_text(
            "#pragma once\n"
            "/* generated by make-gpu-sysroot.py (CMake LIBCXX_ASSERTION_HANDLER_FILE equivalent) */\n"
            "#include <__verbose_abort>\n"
            "#define _LIBCPP_ASSERTION_HANDLER(message) _LIBCPP_VERBOSE_ABORT(\"%s\", message)\n")
        print(f"libc++ headers linked from {libcxx_inc}")
    else:
        # Minimal C++ header dir so clang++ sanity probes pass when no
        # llvm-project checkout is supplied.
        (cxx / "version").write_text("#pragma once\n#define _LIBCPP_VERSION 190000\n")

    lib = sysroot / "usr/lib"
    stub_dylib(lib / "libSystem.B.dylib", "/usr/lib/libSystem.B.dylib",
               LIBSYSTEM_SYMBOLS, LIBSYSTEM_DATA)
    for alias in ("libSystem.dylib", "libm.dylib", "libdl.dylib",
                  "libpthread.dylib", "libresolv.dylib", "libc.dylib", "librt.dylib", "libutil.dylib", "libncurses.dylib", "libiconv.dylib"):
        p = lib / alias
        p.unlink(missing_ok=True)
        p.symlink_to("libSystem.B.dylib")
    stub_dylib(lib / "libobjc.A.dylib", "/usr/lib/libobjc.A.dylib",
               ["objc_msgSend", "objc_retain", "objc_release", "objc_alloc",
                "objc_getClass", "sel_registerName", "class_getName"])
    (lib / "libobjc.dylib").unlink(missing_ok=True)
    (lib / "libobjc.dylib").symlink_to("libobjc.A.dylib")
    stub_dylib(lib / "libz.1.dylib", "/usr/lib/libz.1.dylib",
               ["zlibVersion", "crc32", "adler32", "compress", "uncompress",
                "deflate", "inflate", "deflateEnd", "inflateEnd"])
    (lib / "libz.dylib").unlink(missing_ok=True)
    (lib / "libz.dylib").symlink_to("libz.1.dylib")
    stub_dylib(lib / "libc++.1.dylib", "/usr/lib/libc++.1.dylib",
               ["_Znwm", "_Znam", "_ZdlPv", "_ZdaPv", "__cxa_throw",
                "__cxa_allocate_exception", "__cxa_begin_catch", "__cxa_end_catch"])
    (lib / "libc++.dylib").unlink(missing_ok=True)
    (lib / "libc++.dylib").symlink_to("libc++.1.dylib")
    stub_dylib(lib / "libc++abi.dylib", "/usr/lib/libc++abi.dylib",
               ["__cxa_throw", "__cxa_allocate_exception", "__gxx_personality_v0"])

    for name, (private, syms) in FRAMEWORKS.items():
        base = sysroot / ("System/Library/PrivateFrameworks" if private
                          else "System/Library/Frameworks")
        fw = base / f"{name}.framework"
        # Prefer real fakeroot framework headers when present (IOKit).
        real = None
        if fakeroot:
            cand = fakeroot / "System/Library/Frameworks" / f"{name}.framework"
            if cand.is_dir():
                real = cand
        if fw.is_symlink():
            fw.unlink()
        ver = fw / "Versions/A"
        ver.mkdir(parents=True, exist_ok=True)
        headers_dst = ver / "Headers"
        if headers_dst.is_symlink():
            headers_dst.unlink()
        headers_dst.mkdir(parents=True, exist_ok=True)
        if real and (real / "Versions/A/Headers").is_dir():
            for entry in sorted((real / "Versions/A/Headers").iterdir()):
                dst = headers_dst / entry.name
                if not dst.exists() and not dst.is_symlink():
                    dst.symlink_to(entry)
        if not (headers_dst / f"{name}.h").exists():
            (headers_dst / f"{name}.h").write_text(
                f"#pragma once\n/* minimal stub header for configure probes */\n")
        for extra_name, extra_text in FRAMEWORK_HEADERS.get(name, {}).items():
            # Preserve hand-expanded headers (e.g. sysroot Metal.h is a
            # superset of this minimal template); overwriting on rerun
            # would silently lose verified enum/API surface.
            if not (headers_dst / extra_name).exists():
                (headers_dst / extra_name).write_text(extra_text)
        stub_dylib(ver / name,
                   f"/System/Library/{'PrivateFrameworks' if private else 'Frameworks'}/{name}.framework/{name}",
                   syms or [f"{name}StubSymbol"])
        # check-env in build-native-metal-plugin.py requires IOGPU.tbd to
        # exist; cctools ld64 has no tapi and links the stub binary instead.
        (fw / f"{name}.tbd").write_text(
            "--- !tapi-tbd\ntbd-version: 4\ntargets: [ arm64e-macos ]\n"
            f"install-name: '/System/Library/{'PrivateFrameworks' if private else 'Frameworks'}"
            f"/{name}.framework/{name}'\n"
            "current-version: 1.0.0\ncompatibility-version: 1.0.0\n"
            "exports:\n  - targets: [ arm64e-macos ]\n    symbols: [ "
            + ", ".join("_" + x.lstrip("_") for x in (syms or [name + "StubSymbol"]))
            + " ]\n...\n")
        for link, target in ((fw / name, f"Versions/Current/{name}"),
                             (fw / "Headers", "Versions/Current/Headers"),
                             (fw / "Versions/Current", "A")):
            link.unlink(missing_ok=True)
            link.symlink_to(target)
    print(f"sysroot ready: {sysroot}")


if __name__ == "__main__":
    main()
