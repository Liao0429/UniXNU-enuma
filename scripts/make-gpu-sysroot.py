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

Usage: make-gpu-sysroot.py <sysroot-dir> <fakeroot-dir>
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
dyld_stub_binder __tlv_bootstrap __dyld_register_func_for_add_image
___chkstk_darwin __availability_version_check _os_log_impl _os_log_fault_impl
""".split()

# Data symbols (quad storage) commonly referenced.
LIBSYSTEM_DATA = """__stack_chk_guard __progname environ optarg optind opterr optopt
stdin stdout stderr __stdinp __stdoutp __stderrp errno _DefaultRuneLocale
kCFAllocatorDefault kCFBooleanTrue kCFBooleanFalse kCFRunLoopDefaultMode
__objc_empty_cache _OBJC_CLASS_$_NSObject _OBJC_METACLASS_$_NSObject
""".split()

FRAMEWORKS = {
    # name: (private?, extra symbols)
    "IOKit": (False, "IOServiceGetMatchingService IOServiceMatching IOServiceOpen IOServiceClose IOConnectCallMethod IOConnectCallStructMethod IOConnectCallScalarMethod IOConnectMapMemory IOConnectUnmapMemory IOObjectRelease IOIteratorNext IORegistryEntryCreateCFProperty IORegistryEntryGetName IOServiceAddMatchingNotification IONotificationPortCreate IONotificationPortGetRunLoopSource IOConnectAddClient IOServiceRequestProbe IOConnectSetNotificationPort IOConnectRelease IOMasterPort kIOMasterPortDefault kIOMainPortDefault".split()),
    "CoreGraphics": (False, "CGMainDisplayID CGDisplayBounds CGColorSpaceCreateDeviceRGB CGContextFillRect".split()),
    "Foundation": (False, "_OBJC_CLASS_$_NSString _OBJC_CLASS_$_NSArray _OBJC_CLASS_$_NSDictionary _OBJC_CLASS_$_NSNumber _OBJC_CLASS_$_NSData _OBJC_CLASS_$_NSError _OBJC_CLASS_$_NSBundle _OBJC_CLASS_$_NSProcessInfo _OBJC_CLASS_$_NSThread _OBJC_CLASS_$_NSLock _OBJC_CLASS_$_NSMutableArray _OBJC_CLASS_$_NSMutableDictionary _OBJC_CLASS_$_NSMutableString NSDefaultRunLoopMode NSLog NSStringFromClass".split()),
    "QuartzCore": (False, "_OBJC_CLASS_$_CALayer _OBJC_CLASS_$_CAMetalLayer _OBJC_CLASS_$_CATransaction".split()),
    "Metal": (False, "MTLCreateSystemDefaultDevice MTLCopyAllDevices _OBJC_CLASS_$_MTLDevice _OBJC_CLASS_$_MTLCommandQueue".split()),
    "IOSurface": (False, "IOSurfaceCreate IOSurfaceLock IOSurfaceUnlock IOSurfaceGetBaseAddress IOSurfaceGetWidth IOSurfaceGetHeight IOSurfaceGetBytesPerRow IOSurfaceGetAllocSize IOSurfaceGetPixelFormat IOSurfaceGetID IOSurfaceLookup IOSurfaceIncrementUseCount IOSurfaceDecrementUseCount".split()),
    "IOGPU": (True, "IOGPUCreateCommandQueue IOGPUNewCommandBuffer".split()),
    "CoreFoundation": (False, []),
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
mach_port_t mach_task_self(void);
#ifdef __cplusplus
}
#endif
"""},
    "QuartzCore": {"CAMetalLayer.h": "#pragma once\n/* stub: real CAMetalLayer API header not available */\n"},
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
typedef long fpos_t; typedef long ssize_t;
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
#ifdef __cplusplus
extern "C" {
#endif
typedef long ssize_t; typedef int pid_t; typedef unsigned uid_t; typedef unsigned gid_t;
typedef long off_t; typedef unsigned mode_t; typedef long useconds_t;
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
#ifdef __cplusplus
}
#endif
""",
    "fcntl.h": """#pragma once
#include <stddef.h>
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
int open(const char *, int, ...); int openat(int, const char *, int, ...);
int fcntl(int, int, ...); int creat(const char *, unsigned);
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
#ifdef __cplusplus
extern "C" {
#endif
typedef long time_t; typedef unsigned long clock_t;
struct timespec { time_t tv_sec; long tv_nsec; };
struct timeval { long tv_sec; int tv_usec; };
struct tm { int tm_sec, tm_min, tm_hour, tm_mday, tm_mon, tm_year, tm_wday, tm_yday, tm_isdst; long tm_gmtoff; const char *tm_zone; };
#define CLOCKS_PER_SEC 1000000
#define CLOCK_REALTIME 0
#define CLOCK_MONOTONIC 6
#define CLOCK_MONOTONIC_RAW 4
#define CLOCK_UPTIME_RAW 8
time_t time(time_t *); double difftime(time_t, time_t); time_t mktime(struct tm *);
char *ctime(const time_t *); char *asctime(const struct tm *);
struct tm *localtime(const time_t *); struct tm *localtime_r(const time_t *, struct tm *);
struct tm *gmtime(const time_t *); struct tm *gmtime_r(const time_t *, struct tm *);
size_t strftime(char *, size_t, const char *, const struct tm *);
char *strptime(const char *, const char *, struct tm *);
int clock_gettime(int, struct timespec *); int clock_getres(int, struct timespec *);
int nanosleep(const struct timespec *, struct timespec *); clock_t clock(void);
void tzset(void); extern long timezone; extern int daylight; extern char *tzname[2];
#ifdef __cplusplus
}
#endif
""",
    "signal.h": """#pragma once
#include <stddef.h>
#ifdef __cplusplus
extern "C" {
#endif
typedef int pid_t; typedef volatile int sig_atomic_t;
typedef unsigned int sigset_t;
struct sigaction { void (*sa_handler)(int); sigset_t sa_mask; int sa_flags; void (*sa_restorer)(void); };
#define SIG_DFL ((void (*)(int))0)
#define SIG_IGN ((void (*)(int))1)
#define SIG_ERR ((void (*)(int))-1)
#define SIGHUP 1
#define SIGINT 2
#define SIGQUIT 3
#define SIGILL 4
#define SIGTRAP 5
#define SIGABRT 6
#define SIGBUS 10
#define SIGFPE 8
#define SIGKILL 9
#define SIGUSR1 30
#define SIGSEGV 11
#define SIGUSR2 31
#define SIGPIPE 13
#define SIGALRM 14
#define SIGTERM 15
#define SIGCHLD 20
#define SIGCONT 19
#define SIGSTOP 17
#define SIGTSTP 18
#define SIG_BLOCK 1
#define SIG_UNBLOCK 2
#define SIG_SETMASK 3
void (*signal(int, void (*)(int)))(int);
int sigaction(int, const struct sigaction *, struct sigaction *);
int kill(pid_t, int); int raise(int);
int sigemptyset(sigset_t *); int sigfillset(sigset_t *); int sigaddset(sigset_t *, int);
int sigdelset(sigset_t *, int); int sigismember(const sigset_t *, int);
int sigprocmask(int, const sigset_t *, sigset_t *); int pthread_sigmask(int, const sigset_t *, sigset_t *);
int sigsuspend(const sigset_t *);
#ifdef __cplusplus
}
#endif
""",
    "ctype.h": """#pragma once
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
struct lconv { char *decimal_point, *thousands_sep, *grouping; };
char *setlocale(int, const char *); struct lconv *localeconv(void);
#ifdef __cplusplus
}
#endif
""",
    "wchar.h": "#pragma once\n#include <stddef.h>\ntypedef int wchar_t;\ntypedef struct { long __opaque[16]; } mbstate_t;\nsize_t wcslen(const wchar_t *);\n",
    "inttypes.h": "#pragma once\n#include <stdint.h>\n#define PRId64 \"lld\"\n#define PRIu64 \"llu\"\n#define PRIx64 \"llx\"\n#define PRId32 \"d\"\n#define PRIu32 \"u\"\n#define PRIx32 \"x\"\n#define PRIdPTR \"ld\"\n#define PRIuPTR \"lu\"\n#define PRIxPTR \"lx\"\n#define SCNd64 \"lld\"\n",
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
    "zlib.h": """#pragma once
#define ZLIB_VERSION "1.3.1"
#define ZLIB_VERNUM 0x1310
#ifdef __cplusplus
extern "C" {
#endif
typedef unsigned long uLong; typedef unsigned uInt; typedef unsigned char Bytef;
const char *zlibVersion(void); uLong crc32(uLong, const Bytef *, uInt); uLong adler32(uLong, const Bytef *, uInt);
int compress(Bytef *, uLong *, const Bytef *, uLong); int uncompress(Bytef *, uLong *, const Bytef *, uLong);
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
        return s if s.startswith("_") or s == "dyld_stub_binder" else "_" + s
    seen = set()
    symbols = [s for s in symbols if not (norm(s) in seen or seen.add(norm(s)))]
    data_symbols = [s for s in data_symbols if norm(s) not in seen]
    for s in symbols:
        name = s if s.startswith("_") or s == "dyld_stub_binder" else "_" + s
        lines.append(f".globl {name}\n{name}: ret")
    if data_symbols:
        lines.append(".data")
        for s in data_symbols:
            name = s if s.startswith("_") else "_" + s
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
            elif not dst.exists() and not dst.is_symlink():
                dst.symlink_to(entry)
    (inc / "arpa").mkdir(exist_ok=True)
    (inc / "arpa/inet.h").write_text(
        "#pragma once\n#include <stdint.h>\n"
        "#ifdef __cplusplus\nextern \"C\" {\n#endif\n"
        "uint16_t htons(uint16_t); uint16_t ntohs(uint16_t);\n"
        "uint32_t htonl(uint32_t); uint32_t ntohl(uint32_t);\n"
        "int inet_pton(int, const char *, void *);\n"
        "const char *inet_ntop(int, const void *, char *, unsigned);\n"
        "unsigned inet_addr(const char *); char *inet_ntoa(struct in_addr);\n"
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
        (inc / name).write_text(text)
    # Minimal C++ header dir so clang++ sanity probes pass; real libc++
    # headers are not available on this host.
    cxx = inc / "c++/v1"
    cxx.mkdir(parents=True, exist_ok=True)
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
