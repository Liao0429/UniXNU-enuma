# GPU plugin trial build summary (2026-12-30, NAS, nice10/ionice-c3/-j3)

## libc++ headers
- Source: official https://github.com/llvm/llvm-project.git sparse clone
  (libcxx/include + libcxxabi/include), commit c430cd6cb40c73b06088b669129fa28bd045ff00
- make-gpu-sysroot.py <sysroot> <fakeroot> <llvm-src> symlinks headers into
  usr/include/c++/v1 (193 entries) + generated __config_site (ABI v1/__1,
  pthread, hardening NONE) + __assertion_handler (CMake-generated equivalent)
- Probe: clang++24 arm64e-macos27 tuple/thread/mutex/atomic/string/vector/
  filesystem/iostream/chrono/future/regex OK (c++17 and c++20)

## Turnip (mesa-tu-macos27, 579 ninja targets in final run)
- build1 (pre-libc++): 505 FAILED, tuple x21 / pthread_types x442
- build2: 561/583 attempted, 500 FAILED (C stub vs fakeroot typedef walls)
- build3: 565/579, 62 FAILED, 495 .o, 11 .a
- build4: 570/579, 14 FAILED, 543 .o, 16 .a
- build5: 572/579, 6 FAILED, 551 .o
- build6: 572/579, 3 FAILED, 554 .o, 18 .a
- build7: 577/579, 6 FAILED (WSI metal + 4 exe links + tu_knl qos)
- build8: 577/579, 5 FAILED (WSI metal + 4 exe links, __tlv_bootstrap)
- build9: 578/578 PASS, 0 FAILED, 557 .o, 20 .a
- libvulkan_freedreno.dylib 18M arm64e PAC00, sha256 b5aefeafd36e82f04adc32e3e4744a613ff469fcab68631c905b880c05b6a8cf
- otool -L: libSystem + IOKit/CoreGraphics/Foundation/QuartzCore/Metal (no libc++)
- Mesa local patch: freedreno_common.h +#include <type_traits>
  (libc++24 <tuple> no longer transitively provides underlying_type_t)
- WSI metal layer compiles against hand-written minimal ObjC framework
  surface in make-gpu-sysroot.py (declarations only, real frameworks at runtime;
  MTLPixelFormat values are documented SDK enum values, verify vs SDK)

## NativeMetal
- build-native-metal-plugin.py --check-env with --mesa-arm64e/--mesa-src
  pointing at this build: 11 checks ok, only cargo/rustc missing
- Not compiled: Rust toolchain not installed on NAS (not installed unprompted)

## Boundaries
- No tablet flashing/partition changes; LineageOS data untouched
- TV Brave kiosk untouched; load stayed ~2.2-5.0 during -j3 builds
