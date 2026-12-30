#!/bin/bash
# Run in the private Ubuntu lab, with a new numeric build ID.
set -euo pipefail
lab="$HOME/lab"
[[ $lab = /home/ubuntu/lab && ${1-} =~ ^[0-9]+$ ]]
tools23="$HOME/tools/llvm23/verified/usr/lib"
tc=(env LD_LIBRARY_PATH="$tools23/x86_64-linux-gnu" PATH="$tools23/llvm-23/bin:$PATH")
d="$lab/probes/mount-$1"
mkdir "$d"
cd "$d"
cc -std=c11 -O2 -Wall -Wextra -Werror "$lab/tools/test-volumes.c" -o test
./test
mkdir bootshim
for f in "$lab/os-ro/root/"{sbin/mount,bin/df,usr/bin/stat,bin/ls,usr/bin/du,System/Library/Filesystems/apfs.fs/Contents/Resources/apfs_boot_util};do "${tc[@]}" llvm-nm --arch=arm64e -u "$f";done|sort -u > library-imports.txt
for symbol in stat statfs access write __stack_chk_guard __stack_chk_fail;do grep -Fx "_$symbol" library-imports.txt;done
# Link-only import table. It contains symbol labels, no function bodies, and is never packaged.
cat > imports.s <<'EOF'
.text
.globl ___stack_chk_fail, dyld_stub_binder
___stack_chk_fail:
dyld_stub_binder:
.data
.globl ___stack_chk_guard
___stack_chk_guard:
EOF
cat > syscalls.s <<'EOF'
.text
.globl _access, _write, _statfs, _stat
_access:
_write:
_statfs:
_stat:
EOF
/opt/unixnu-linux/llvm/bin/clang -target arm64e-apple-macos27.0 -c syscalls.s -o syscalls.o
/opt/unixnu-linux/CommandLineTools/usr/bin/ld -Z -arch arm64e -dylib -platform_version macos 27.0 27.3 -install_name /usr/lib/system/libsystem_kernel.dylib -o libsystem_kernel.dylib syscalls.o
/opt/unixnu-linux/llvm/bin/clang -target arm64e-apple-macos27.0 -c imports.s -o imports.o
/opt/unixnu-linux/CommandLineTools/usr/bin/ld -Z -arch arm64e -dylib -platform_version macos 27.0 27.3 -install_name /usr/lib/libSystem.B.dylib -compatibility_version 1 -current_version 1359.40.3 -o link-only.dylib imports.o -reexport_library libsystem_kernel.dylib
/opt/unixnu-linux/llvm/bin/clang -target arm64e-apple-macos27.0 -Oz -Wall -Wextra -Werror -std=c11 -nostdinc -c "$lab/tools/volume-check.c" -o checker.o
"${tc[@]}" llvm-nm -u checker.o
/opt/unixnu-linux/CommandLineTools/usr/bin/ld -Z -arch arm64e -platform_version macos 27.0 27.3 -adhoc_codesign -o bootshim/apfs_boot_util checker.o link-only.dylib -L.
file bootshim/apfs_boot_util
"${tc[@]}" llvm-objdump --macho --dylibs-used bootshim/apfs_boot_util
"$lab/apps/ipsw/ipsw" macho info --sig --no-color bootshim/apfs_boot_util
sha256sum bootshim/apfs_boot_util "$lab/tools/volume-check.c"
file bootshim/apfs_boot_util | grep -F "arm64e (caps: PAC00) executable"
