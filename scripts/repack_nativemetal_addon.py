#!/usr/bin/env python3
"""Swap NativeAdrenoMetal.bundle between zero-Vulkan NativeMetal A650 and AdrenoMetal backup."""
import argparse
import shutil
import struct
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR / "icloud"))
import repack_icloud_addon as ria  # noqa: E402

FW_DIR = SCRIPT_DIR.parent / ".cache/firmware/adreno"
DEFAULT_BUNDLE = SCRIPT_DIR.parent / "out/nm-a650-staging/NativeAdrenoMetal.bundle"


def extract_trustcache_cdhashes(bundle_path: Path) -> set[bytes]:
    raw = bundle_path.read_bytes()
    n = struct.unpack_from("<I", raw, 0)[0]
    offs = list(struct.unpack_from(f"<{n}I", raw, 4))
    out: set[bytes] = set()
    for i, off in enumerate(offs):
        end = offs[i + 1] if i + 1 < n else len(raw)
        mod = raw[off:end]
        if len(mod) < 24:
            continue
        ver, _uuid, count = struct.unpack_from("<I16sI", mod, 0)
        if ver != 2:
            continue
        pos = 24
        for _ in range(count):
            if pos + 24 > len(mod):
                break
            out.add(mod[pos : pos + 20])
            pos += 24
    return out


def verify_addon_trustcache(entries, trust_path: Path) -> tuple[int, int]:
    trusted = extract_trustcache_cdhashes(trust_path)
    total = 0
    missing = []
    for rel, _mode, raw in entries:
        if len(raw) < 32:
            continue
        magic = struct.unpack_from("<I", raw, 0)[0]
        if magic != 0xFEEDFACF:
            continue
        total += 1
        cdh = ria.macho_cdhash_sha256(raw)
        if cdh not in trusted:
            missing.append((rel, cdh.hex()))
    if missing:
        lines = "\n".join(f"  MISSING {rel} ({h})" for rel, h in missing)
        raise RuntimeError(f"Trustcache missing {len(missing)}/{total} Mach-O entries:\n{lines}")
    return total, 0


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--mode", choices=("native", "adreno"), required=True)
    ap.add_argument("--bundle", type=Path, default=DEFAULT_BUNDLE)
    ap.add_argument("--firmware-dir", type=Path, default=FW_DIR)
    ap.add_argument("--base-suffix", default="v63-adreno.bak")
    ap.add_argument("--base-addon", type=Path, default=None,
                    help="Explicit base NGPUADD2 archive to update in-place (preserves all non-GPU entries).")
    ap.add_argument("--base-trust", type=Path, default=None,
                    help="Explicit base owner-trust bundle to update in-place.")
    ap.add_argument("--in-place", action="store_true",
                    help="Replace only NativeAdrenoMetal.bundle inside current gpuaddon-nativemetal.bin, preserving all non-GPU entries.")
    args = ap.parse_args()

    fw = args.firmware_dir.resolve()
    addon = fw / ("gpuaddon-nativemetal.bin" if args.mode == "native" else "gpuaddon.bin")
    trust = fw / ("owner-trust-nativemetal.bundle" if args.mode == "native" else "owner-trust.bundle")
    if args.mode == "adreno":
        addon_bak = fw / f"gpuaddon.bin.{args.base_suffix}"
        trust_bak = fw / f"owner-trust.bundle.{args.base_suffix}"
        if not addon_bak.is_file() or not trust_bak.is_file():
            raise FileNotFoundError(f"Missing AdrenoMetal backups in {fw}")
        shutil.copyfile(addon_bak, addon)
        shutil.copyfile(trust_bak, trust)
        print(f"RESTORED AdrenoMetal baseline ({addon.stat().st_size} B, trust {trust.stat().st_size} B)")
        return

    if args.base_addon is not None:
        addon_bak = args.base_addon.resolve()
        trust_bak = args.base_trust.resolve() if args.base_trust else trust
    elif args.in_place:
        addon_bak = addon
        trust_bak = trust
    else:
        addon_bak = fw / f"gpuaddon.bin.{args.base_suffix}"
        trust_bak = fw / f"owner-trust.bundle.{args.base_suffix}"

    if not addon_bak.is_file() or not trust_bak.is_file():
        raise FileNotFoundError(f"Missing base addon/trust: {addon_bak} / {trust_bak}")

    bundle = args.bundle.resolve()
    nm_bin = bundle / "NativeAdrenoMetal"
    nm_info = bundle / "Info.plist"
    nm_cr = bundle / "_CodeSignature/CodeResources"
    for p in (nm_bin, nm_info, nm_cr):
        if not p.is_file():
            raise FileNotFoundError(f"Missing {p}")

    nm_raw = nm_bin.read_bytes()
    cdhash = ria.macho_cdhash_sha256(nm_raw)

    drop_rels = {
        "addons/NativeAdrenoMetal.bundle/libvulkan_freedreno.dylib",
        "addons/NativeAdrenoMetal.bundle/NativeAdrenoMetal",
        "addons/NativeAdrenoMetal.bundle/Info.plist",
        "addons/NativeAdrenoMetal.bundle/_CodeSignature/CodeResources",
    }
    nm_pack = bundle / "air-cache.nmpack"
    if nm_pack.is_file():
        drop_rels.add("addons/NativeAdrenoMetal.bundle/air-cache.nmpack")

    base_entries = ria.read_ngpuadd2(addon_bak)
    new_entries = [(rel, mode, raw) for rel, mode, raw in base_entries if rel not in drop_rels]
    new_entries.extend([
        ("addons/NativeAdrenoMetal.bundle/NativeAdrenoMetal", 0o755, nm_raw),
        ("addons/NativeAdrenoMetal.bundle/Info.plist", 0o644, nm_info.read_bytes()),
        ("addons/NativeAdrenoMetal.bundle/_CodeSignature/CodeResources", 0o644, nm_cr.read_bytes()),
    ])
    if nm_pack.is_file():
        new_entries.append(("addons/NativeAdrenoMetal.bundle/air-cache.nmpack", 0o644, nm_pack.read_bytes()))

    rels = [r for r, _m, _raw in new_entries]
    if len(rels) != len(set(rels)):
        raise RuntimeError("Duplicate entry detected in NGPUADD2 repack")

    ria.write_ngpuadd2(addon, new_entries)
    new_mod = ria.build_tc_v2_module([cdhash])
    ria.append_trust_bundle(trust_bak, trust, new_mod)

    total_macho, missing = verify_addon_trustcache(new_entries, trust)
    print(
        f"SWAPPED zero-Vulkan NativeMetal A650: entries={len(base_entries)}->{len(new_entries)} "
        f"addon={addon.stat().st_size} B trust={trust.stat().st_size} B "
        f"4K_cdhash={cdhash.hex()} trustcache={total_macho - missing}/{total_macho} OK"
    )


if __name__ == "__main__":
    main()
