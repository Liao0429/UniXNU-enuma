#!/bin/bash
# enuma UEFI FD build (NAS): CLANGPDB via UniXNU resolver, CPU-limited for TV
# Prereq: repos/UniXNU, repos/uefi-enuma (7a1acbb), work-enuma/.cache/firmware vendor inputs
cd ~/unixnu-enuma-macos
export PATH=$PWD/toolchain-user/bin:$HOME/.local/bin:$PATH
echo "START $(date -Is)"
timeout 5400 nice -n 10 ionice -c3 python3 repos/UniXNU/unixnu build firmware -D work-enuma --uefi repos/uefi-enuma --out out-fw -j 3
echo "EXIT=$? $(date -Is)"
ls -la repos/uefi-enuma/Build/enumaPkg/DEBUG_CLANGPDB/FV/SILICIUM_UEFI.fd 2>&1
sha256sum repos/uefi-enuma/Build/enumaPkg/DEBUG_CLANGPDB/FV/SILICIUM_UEFI.fd 2>&1
