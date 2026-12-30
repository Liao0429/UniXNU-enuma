#!/usr/bin/env bash
# Build just the open host implementation of apple-gfx-mmio, never the guest extensions.
set -euo pipefail
lab="$HOME/lab"
test "$(realpath "$lab")" = /home/ubuntu/lab
src="$lab/src/reims-arm64"
trans="$lab/src/pvg-translation"
project="$lab/work/pvg-host"
test "$(git --git-dir="$src/.git" rev-parse FETCH_HEAD)" = 4736dda39cd85b3af676217b0e52bc2e9bba8149
test "$(git --git-dir="$trans/.git" rev-parse FETCH_HEAD)" = fa07d59e81580a8f1378077a1f2e38da0cc90b9a
code="$lab/work/pvg-metal"
if ! test -e "$code"; then
    mkdir "$code"
    git --git-dir="$trans/.git" archive FETCH_HEAD Cargo.toml LICENSE crates/metal2vulkan crates/metal2vulkan-air crates/metal2vulkan-runtime | tar -xf - -C "$code"
fi
if ! test -e "$project";then
    mkdir "$project"
    git --git-dir="$src/.git" archive FETCH_HEAD .cargo Cargo.toml Cargo.lock crates xtask LICENSE | tar -xf - -C "$project"
fi
if ! test -e "$project/guest/bundle/tests/stitchable.metal";then
    git --git-dir="$src/.git" archive FETCH_HEAD guest/bundle/tests/stitchable.metal | tar -xf - -C "$project"
fi
python3 -B - "$project" "$code" "$trans" <<'PY'
from pathlib import Path
import sys
path=Path(sys.argv[1])/'Cargo.toml'
s=path.read_text()
before=s
for crate in ('metal2vulkan-runtime','metal2vulkan'):
    pattern=crate+' = { git = "https://github.com/steelbrain/metal2vulkan", rev = "fa07d59e81580a8f1378077a1f2e38da0cc90b9a" }'
    local=crate+' = { path = "'+sys.argv[2]+'/crates/'+crate+'" }'
    old=crate+' = { path = "'+sys.argv[3]+'/crates/'+crate+'" }'
    assert sum(s.count(x) for x in (pattern,local,old))==1
    s=s.replace(pattern,local).replace(old,local)
feature='"sdl-unix-console-build"'
sdl='sdl3-sys = { version = "=0.7.2", default-features = false, features = ['
assert s.count(sdl)==1
if feature not in s:s=s.replace(sdl,sdl+'\n    '+feature+',')
if before!=s:path.write_text(s)
PY
cd "$project"
llvm="$HOME/tools/llvm23/verified/usr/lib"
rust="$lab/apps/rust-pvg"
test -x "$rust/bin/rustc" && test -x "$llvm/llvm-23/bin/llvm-as"
function rust_local() {
  env PATH="$rust/bin:$llvm/llvm-23/bin:$PATH" LD_LIBRARY_PATH="$llvm/x86_64-linux-gnu" \
    CARGO_HOME="$lab/work/pvg-cargo" CARGO_INCREMENTAL=0 CARGO_PROFILE_RELEASE_LTO=false \
    CARGO_PROFILE_RELEASE_DEBUG=0 CARGO_PROFILE_RELEASE_CODEGEN_UNITS=16 CARGO_NET_RETRY=3 \
    cargo --config 'profile.release.rustflags=["-Zthreads=2"]' "$@"
}
sha256sum Cargo.lock
rust_local build --release --locked --no-default-features --features vulkan --lib -j 3 -p reims-vgpu-c
sha256sum target/release/libreims_vgpu_c.{so,a}
du -sh target "$lab/work/pvg-cargo"
