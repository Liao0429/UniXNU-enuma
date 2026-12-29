# Source this before running build-turnip-darwin.py / build-native-metal-plugin.py
# on Linux. Fixes the three observed defaults:
#  1. fake xcrun --show-sdk-path echoes the literal sdk name ("macosx")
#     unless UNIXNU_SDKROOT is set -> -isysroot macosx.
#  2. fake xcrun --find clang falls back to /usr/bin/clang (14, GNU ld)
#     unless XNU_TOOLCHAIN_BIN points at the CommandLineTools usr/bin.
#  3. clang driver finds `ld` via PATH -> /usr/bin/ld (GNU) unless the
#     CommandLineTools usr/bin (cctools ld64) is first in PATH.
# Usage: GPU_SYSROOT=<sysroot> . ./gpu-sdk-env.sh
CLT_BIN=/opt/unixnu-linux/CommandLineTools/usr/bin
export PATH="$CLT_BIN:$PATH"
export XNU_TOOLCHAIN_BIN="$CLT_BIN"
export UNIXNU_SDKROOT="${GPU_SYSROOT:-$HOME/unixnu-enuma-macos/gpu-sdk-test/sysroot}"
export SDKROOT="$UNIXNU_SDKROOT"
# Host tools built/downloaded in gpu-sdk-test (glslangValidator >= 12.2;
# Ubuntu jammy apt has 11.8, too old for Mesa 26.2 configure).
if [ -d "$HOME/unixnu-enuma-macos/gpu-sdk-test/host-tools/bin" ]; then
  export PATH="$HOME/unixnu-enuma-macos/gpu-sdk-test/host-tools/bin:$PATH"
fi
