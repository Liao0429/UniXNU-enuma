#!/usr/bin/env python3
"""Declarative, deterministic single-entry assembler for enuma's NGPUADD2 rootfs overlay
and owner-trust-nativemetal.bundle (replacing legacy snowball repack_*_addon.py scripts).

Subsystems live outside Git under `.cache/overlays/{gpu-nativemetal,audio,wireless,system}/`
and are declared in `profiles/enuma/overlay-manifest.json`.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import sys
import zlib


REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MANIFEST = REPO_ROOT / "profiles/enuma/overlay-manifest.json"
DEFAULT_ADDON = REPO_ROOT / ".cache/firmware/adreno/gpuaddon-nativemetal.bin"
DEFAULT_TRUST = REPO_ROOT / ".cache/firmware/adreno/owner-trust-nativemetal.bundle"
DEFAULT_BASE_TRUST = REPO_ROOT / "out/apple-inputs/original-static-system.bundle"

FORBIDDEN_DEFAULT = (
    "daemons/com.apple.bluetoothd.plist",
    "addons/NativeAdrenoMetal.bundle/libvulkan_freedreno.dylib",
    "firmware/adsp/adsp.mbn",
    "wifi-bin/locationd",
)

MANDATORY_CORE = (
    "addons/NativeAdrenoMetal.bundle/NativeAdrenoMetal",
    "addons/NativeAdrenoMetal.bundle/Info.plist",
    "addons/NativeAdrenoMetal.bundle/_CodeSignature/CodeResources",
    "addons/NativeAdrenoMetal.bundle/air-cache.nmpack",
    "addons/NativeAdrenoMetal.publish",
    "bin/adrenoprobed",
    "audio/EnumaAudio.driver/EnumaAudio",
    "audio/EnumaAudio.driver/Info.plist",
    "wifi-bin/unixnu-wpa_supplicant",
    "etc/wifi/wpa_supplicant.conf",
    "bt-sbin/bluetoothd",
    "bt-sbin/BlueTool",
    "appsync-lib/QcaBTType0.dylib",
    "daemons/com.apple.BlueTool.plist",
    "appsync-lib/enuma_locationd_shim.dylib",
    "xpc/launchd.plist",
    "xpc/launchd.plist.sig",
    "appsync-lib/UniXNUAppSync.dylib",
    "appsync-lib/libunixnu-ldid.dylib",
    "appsync-lib/libredwood_store.dylib",
    "appsync-lib/libredwood_fp.dylib",
    "appsync-coreservices/SpringBoard.app/SpringBoard",
    "appsync-helper/com.apple.MobileInstallationHelperService",
    "wifi-bin/installd",
    "wifi-bin/enuma-ls-sync",
    "wifi-bin/redwood_fpdec",
    "wifi-bin/ldid",
    "wifi-bin/redwood_anisetted",
    "icloud-accounts/accountsd",
    "icloud-apps/Preferences.app/Preferences",
    "icloud-apps/AppStore.app/AppStore",
)


def read_ngpuadd2(path: Path):
    data = path.read_bytes()
    if len(data) < 24:
        raise ValueError(f"NGPUADD2 file too small: {path}")
    magic, count, zero, total = struct.unpack_from("<8sIIQ", data, 0)
    if magic != b"NGPUADD2" or zero != 0 or total != len(data) or count == 0:
        raise ValueError(f"Invalid NGPUADD2 header in {path} (magic={magic!r}, zero={zero}, count={count}, total={total}, len={len(data)})")
    entries = []
    off = 24
    for _ in range(count):
        plen, mode, raw_sz, comp_sz = struct.unpack_from("<IIQQ", data, off)
        off += 24
        rel = data[off : off + plen].rstrip(b"\x00").decode("utf-8")
        off = (off + plen + 7) & ~7
        payload = data[off : off + comp_sz]
        off = (off + comp_sz + 7) & ~7
        raw = payload if comp_sz == raw_sz else zlib.decompress(payload)
        if len(raw) != raw_sz:
            raise ValueError(f"Size mismatch for {rel}: got {len(raw)} expected {raw_sz}")
        entries.append((rel, mode, raw))
    return entries


def write_ngpuadd2(path: Path, entries):
    chunks = []
    for rel, mode, raw in entries:
        rel_b = rel.encode("utf-8") + b"\x00"
        comp = zlib.compress(raw, 6)
        payload = comp if len(comp) < len(raw) else raw
        hdr = struct.pack("<IIQQ", len(rel_b), mode, len(raw), len(payload))
        rec = hdr + rel_b + b"\x00" * ((-len(rel_b)) & 7) + payload + b"\x00" * ((-len(payload)) & 7)
        chunks.append(rec)
    body = b"".join(chunks)
    total = 24 + len(body)
    header = struct.pack("<8sIIQ", b"NGPUADD2", len(entries), 0, total)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(header + body)
    os.replace(tmp, path)


def cdhash_from_superblob(blob: bytes) -> bytes:
    if len(blob) < 12:
        raise ValueError("SuperBlob too short")
    sb_magic, _sb_len, sb_cnt = struct.unpack_from(">3I", blob, 0)
    if sb_magic != 0xFADE0CC0:
        raise ValueError(f"Invalid SuperBlob magic: 0x{sb_magic:08x}")
    for i in range(sb_cnt):
        _slot, off = struct.unpack_from(">II", blob, 12 + i * 8)
        cd_magic, cd_len = struct.unpack_from(">II", blob, off)
        if cd_magic == 0xFADE0C02:
            hash_type = blob[off + 37]
            page_shift = blob[off + 39]
            if hash_type != 2:
                raise ValueError(f"Expected SHA256 CodeDirectory (hashType=2), got {hash_type}")
            if page_shift != 12:
                raise ValueError(f"Expected 4 KiB pageSize (2^12=4096), got 2^{page_shift}={1 << page_shift}")
            return hashlib.sha256(blob[off : off + cd_len]).digest()[:20]
    raise ValueError("No CodeDirectory (0xFADE0C02) found in SuperBlob")


def _macho_superblob(data: bytes) -> bytes:
    if len(data) < 32:
        raise ValueError("Data too short for thin 64-bit Mach-O")
    magic, _cpu, _subtype, _kind, ncmds, _sizeofcmds = struct.unpack_from("<6I", data, 0)
    if magic != 0xFEEDFACF:
        raise ValueError("Not a thin 64-bit Mach-O (0xFEEDFACF)")
    at = 32
    cs_off = cs_sz = 0
    for _ in range(ncmds):
        cmd, cmdsize = struct.unpack_from("<II", data, at)
        if cmd == 0x1D:
            cs_off, cs_sz = struct.unpack_from("<II", data, at + 8)
            break
        at += cmdsize
    if not cs_off or cs_off + cs_sz > len(data):
        raise ValueError("Missing or truncated LC_CODE_SIGNATURE")
    return data[cs_off : cs_off + cs_sz]


def is_macho_64(data: bytes) -> bool:
    return len(data) >= 4 and struct.unpack_from("<I", data, 0)[0] == 0xFEEDFACF


def macho_cdhash_sha256(data: bytes) -> bytes:
    return cdhash_from_superblob(_macho_superblob(data))


def verify_ls_sync_entitlements(data: bytes) -> None:
    blob = _macho_superblob(data)
    sb_magic, _sb_len, sb_cnt = struct.unpack_from(">3I", blob, 0)
    if sb_magic != 0xFADE0CC0:
        raise ValueError("Invalid SuperBlob magic in enuma-ls-sync")
    required_keys = (
        b"com.apple.lsapplicationworkspace.rebuildappdatabases",
        b"com.apple.private.coreservices.canmaplsdatabase",
        b"com.apple.private.coreservices.canmodifydatabase",
    )
    for i in range(sb_cnt):
        _slot, off = struct.unpack_from(">II", blob, 12 + i * 8)
        ent_magic, ent_len = struct.unpack_from(">II", blob, off)
        if ent_magic == 0xFADE7171:
            if ent_len < 8 or off + ent_len > len(blob):
                raise ValueError("Truncated XML entitlements slot in enuma-ls-sync")
            ent_xml = blob[off + 8 : off + ent_len]
            for key in required_keys:
                if key not in ent_xml:
                    raise ValueError(f"enuma-ls-sync entitlements missing {key.decode('ascii')}")
            return
    raise ValueError("enuma-ls-sync LC_CODE_SIGNATURE missing XML entitlements (0xFADE7171)")


def verify_detached_sig_matches(sig_bytes: bytes, target_bytes: bytes, rel: str) -> bytes:
    cdh = cdhash_from_superblob(sig_bytes)
    _sb_magic, _sb_len, sb_cnt = struct.unpack_from(">3I", sig_bytes, 0)
    for i in range(sb_cnt):
        _slot, off = struct.unpack_from(">II", sig_bytes, 12 + i * 8)
        cd_magic, _cd_len = struct.unpack_from(">II", sig_bytes, off)
        if cd_magic == 0xFADE0C02:
            hash_offset = struct.unpack_from(">I", sig_bytes, off + 16)[0]
            n_code_slots = struct.unpack_from(">I", sig_bytes, off + 28)[0]
            page_size = 1 << sig_bytes[off + 39]
            expected_slots = (len(target_bytes) + page_size - 1) // page_size
            if n_code_slots != expected_slots:
                raise ValueError(f"{rel}: slot count mismatch ({n_code_slots} vs {expected_slots})")
            for s in range(n_code_slots):
                chunk = target_bytes[s * page_size : (s + 1) * page_size]
                got = hashlib.sha256(chunk).digest()
                stored = sig_bytes[off + hash_offset + s * 32 : off + hash_offset + (s + 1) * 32]
                if got != stored:
                    raise ValueError(f"{rel}: detached signature page {s} SHA-256 mismatch")
            return cdh
    raise ValueError(f"{rel}: missing CodeDirectory in detached signature")


def parse_trust_bundle(raw: bytes):
    n = struct.unpack_from("<I", raw, 0)[0]
    offs = list(struct.unpack_from(f"<{n}I", raw, 4))
    modules = []
    for i, off in enumerate(offs):
        end = offs[i + 1] if i + 1 < n else len(raw)
        modules.append(raw[off:end])
    return modules


def extract_cdhashes_from_module(mod: bytes):
    if len(mod) < 24:
        return []
    ver, _uuid, cnt = struct.unpack_from("<I16sI", mod, 0)
    if ver != 2:
        raise ValueError(f"Unsupported TrustCache module version: {ver}")
    out = []
    off = 24
    for _ in range(cnt):
        if off + 24 > len(mod):
            raise ValueError("Truncated TrustCache v2 entry")
        out.append(mod[off : off + 20])
        off += 24
    return out


def extract_all_cdhashes(bundle_path: Path):
    s = set()
    for mod in parse_trust_bundle(bundle_path.read_bytes()):
        for h in extract_cdhashes_from_module(mod):
            s.add(h)
    return s


def build_tc_v2_module(cdhashes, seed: bytes = b"enuma-rootfs-overlay-v2-tc:"):
    unique = sorted(set(cdhashes))
    uuid = hashlib.sha256(seed + b"".join(unique)).digest()[:16]
    hdr = struct.pack("<I16sI", 2, uuid, len(unique))
    entries = b"".join(h + struct.pack("<BBBB", 2, 0, 0, 0) for h in unique)
    return hdr + entries


def write_trust_bundle(dst_bundle: Path, modules):
    n = len(modules)
    hdr_len = 4 + 4 * n
    offs = []
    cur = hdr_len
    for m in modules:
        offs.append(cur)
        cur += len(m)
    hdr = struct.pack(f"<I{n}I", n, *offs)
    tmp = dst_bundle.with_suffix(dst_bundle.suffix + ".tmp")
    tmp.write_bytes(hdr + b"".join(modules))
    os.replace(tmp, dst_bundle)


def append_trust_bundle(src_bundle: Path, dst_bundle: Path, new_module: bytes):
    modules = parse_trust_bundle(src_bundle.read_bytes())
    modules.append(new_module)
    write_trust_bundle(dst_bundle, modules)


def classify_subsystem(rel: str) -> str:
    if rel.startswith(("addons/NativeAdrenoMetal", "bin/adrenoprobed",
                       "daemons/org.blu-sharky.adrenoprobed.plist",
                       "daemons/com.apple.iomfb_fdr_loader.plist")):
        return "gpu-nativemetal"
    if rel.startswith("audio/"):
        return "audio"
    if rel in ("wifi-bin/unixnu-wpa_supplicant", "etc/wifi/wpa_supplicant.conf",
               "bt-sbin/bluetoothd", "bt-sbin/BlueTool",
               "appsync-lib/QcaBTType0.dylib", "daemons/com.apple.BlueTool.plist",
               "appsync-lib/enuma_locationd_shim.dylib"):
        return "wireless"
    return "system"


def bootstrap_from_existing(manifest_path: Path, addon_path: Path, trust_path: Path,
                            base_trust_path: Path, overlay_root: Path):
    entries = read_ngpuadd2(addon_path)
    subsystems = {k: {"enabled": True, "entries": []} for k in ("gpu-nativemetal", "audio", "wireless", "system")}
    overlay_cdhs = set()
    by_rel = {}
    for rel, mode, raw in entries:
        by_rel[rel] = raw
    for rel, mode, raw in entries:
        sub = classify_subsystem(rel)
        dst = overlay_root / sub / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(raw)
        rec = {"path": rel, "mode": f"0{mode:o}", "required": True}
        if is_macho_64(raw):
            rec["expect_macho"] = True
            overlay_cdhs.add(macho_cdhash_sha256(raw))
        if rel == "xpc/launchd.plist.sig":
            rec["expect_detached_cs"] = True
            overlay_cdhs.add(verify_detached_sig_matches(raw, by_rel["xpc/launchd.plist"], rel))
        if rel == "wifi-bin/enuma-ls-sync":
            rec["check_ls_entitlements"] = True
            verify_ls_sync_entitlements(raw)
        subsystems[sub]["entries"].append(rec)

    base_cdhs = extract_all_cdhashes(base_trust_path)
    cur_cdhs = extract_all_cdhashes(trust_path)
    extra = sorted(cur_cdhs - base_cdhs - overlay_cdhs)
    extra_objs = [
        {"name": f"rootfs-base-{i}", "cdhash": h.hex(), "required": True}
        for i, h in enumerate(extra)
    ]

    manifest = {
        "schema_version": 1,
        "overlay_root": ".cache/overlays",
        "base_trust_bundle": "out/apple-inputs/original-static-system.bundle",
        "output_addon": ".cache/firmware/adreno/gpuaddon-nativemetal.bin",
        "output_trust_bundle": ".cache/firmware/adreno/owner-trust-nativemetal.bundle",
        "trust_module_uuid_seed": "enuma-rootfs-overlay-v2-tc:",
        "forbidden_entries": list(FORBIDDEN_DEFAULT),
        "extra_rootfs_cdhashes": extra_objs,
        "subsystems": subsystems,
    }
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    counts = {k: len(v["entries"]) for k, v in subsystems.items()}
    print(f"BOOTSTRAP OK: total={len(entries)} subsystems={counts} overlay_cdhs={len(overlay_cdhs)} extra_rootfs_cdhs={len(extra_objs)}")


def assemble(manifest_path: Path, stage_nm_bundle: Path | None, check_only: bool):
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    overlay_root = REPO_ROOT / manifest["overlay_root"]
    base_trust_path = REPO_ROOT / manifest["base_trust_bundle"]
    out_addon = REPO_ROOT / manifest["output_addon"]
    out_trust = REPO_ROOT / manifest["output_trust_bundle"]
    seed = manifest.get("trust_module_uuid_seed", "enuma-rootfs-overlay-v2-tc:").encode("utf-8")
    forbidden = set(manifest.get("forbidden_entries", FORBIDDEN_DEFAULT))

    if stage_nm_bundle is not None:
        dst_bundle = overlay_root / "gpu-nativemetal/addons/NativeAdrenoMetal.bundle"
        if not stage_nm_bundle.is_dir():
            raise FileNotFoundError(f"--stage-nm-bundle dir not found: {stage_nm_bundle}")
        dst_bundle.mkdir(parents=True, exist_ok=True)
        for src_file in stage_nm_bundle.rglob("*"):
            if src_file.is_file():
                rel_in = src_file.relative_to(stage_nm_bundle)
                target = dst_bundle / rel_in
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src_file, target)

    if not base_trust_path.is_file():
        raise FileNotFoundError(f"Missing base_trust_bundle: {base_trust_path}")

    entries = []
    seen = set()
    by_rel = {}
    overlay_cdhs = []
    macho_count = 0
    sig_count = 0

    for sub_name, sub_cfg in manifest["subsystems"].items():
        if not sub_cfg.get("enabled", True):
            continue
        for spec in sub_cfg["entries"]:
            rel = spec["path"]
            if rel in forbidden:
                raise ValueError(f"FORBIDDEN entry declared in manifest: {rel}")
            if rel in seen:
                raise ValueError(f"DUPLICATE entry across subsystems: {rel}")
            mode = int(spec["mode"], 8)
            fpath = overlay_root / sub_name / rel
            if not fpath.is_file():
                if spec.get("required", True):
                    raise FileNotFoundError(f"MISSING required overlay file: {fpath}")
                continue
            raw = fpath.read_bytes()
            if len(raw) == 0:
                raise ValueError(f"EMPTY overlay file: {fpath}")

            if spec.get("expect_macho", False) or is_macho_64(raw):
                cdh = macho_cdhash_sha256(raw)
                overlay_cdhs.append(cdh)
                macho_count += 1
            if spec.get("check_ls_entitlements", False):
                verify_ls_sync_entitlements(raw)

            seen.add(rel)
            by_rel[rel] = raw
            entries.append((rel, mode, raw))

    # Mandatory core check (prevents e.g. missing EnumaAudio.driver regression)
    for req_rel in MANDATORY_CORE:
        if req_rel not in seen:
            raise ValueError(f"MISSING MANDATORY core member: {req_rel}")

    # Verify detached signatures match their target plist
    for sub_name, sub_cfg in manifest["subsystems"].items():
        if not sub_cfg.get("enabled", True):
            continue
        for spec in sub_cfg["entries"]:
            if spec.get("expect_detached_cs", False):
                rel = spec["path"]
                target_rel = rel[:-4] if rel.endswith(".sig") else ""
                if target_rel not in by_rel:
                    raise ValueError(f"Detached signature {rel} missing target {target_rel}")
                cdh = verify_detached_sig_matches(by_rel[rel], by_rel[target_rel], rel)
                overlay_cdhs.append(cdh)
                sig_count += 1

    extra_cdhs = []
    for obj in manifest.get("extra_rootfs_cdhashes", []):
        h = bytes.fromhex(obj["cdhash"])
        if len(h) != 20:
            raise ValueError(f"Invalid CDHash length for {obj.get('name')}")
        extra_cdhs.append(h)

    all_overlay_cdhs = sorted(set(overlay_cdhs + extra_cdhs))
    if check_only:
        print(f"CHECK OK: entries={len(entries)} macho={macho_count} sig={sig_count} extra_rootfs={len(extra_cdhs)} unique_overlay_cdhs={len(all_overlay_cdhs)}")
        return

    out_addon.parent.mkdir(parents=True, exist_ok=True)
    out_trust.parent.mkdir(parents=True, exist_ok=True)
    write_ngpuadd2(out_addon, entries)

    base_mods = parse_trust_bundle(base_trust_path.read_bytes())
    new_mod = build_tc_v2_module(all_overlay_cdhs, seed=seed)
    write_trust_bundle(out_trust, base_mods + [new_mod])

    # Fail-fast read-back verification
    rb_entries = read_ngpuadd2(out_addon)
    if len(rb_entries) != len(entries):
        raise ValueError(f"Read-back entry count mismatch: {len(rb_entries)} vs {len(entries)}")
    rb_cdhs = extract_all_cdhashes(out_trust)
    missing = [h.hex() for h in all_overlay_cdhs if h not in rb_cdhs]
    if missing:
        raise ValueError(f"TRUSTCACHE READ-BACK MISSING {len(missing)} CDHashes: {missing[:5]}")

    print(
        f"ASSEMBLE OK: addon={out_addon.name} ({out_addon.stat().st_size} B, {len(rb_entries)} entries) "
        f"trust={out_trust.name} ({out_trust.stat().st_size} B, {len(base_mods) + 1} modules, "
        f"macho={macho_count}/{macho_count} sig={sig_count}/{sig_count} extra={len(extra_cdhs)}/{len(extra_cdhs)} OK)"
    )


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    ap.add_argument("--bootstrap-from-existing", action="store_true")
    ap.add_argument("--stage-nm-bundle", type=Path, default=None)
    ap.add_argument("--check-only", action="store_true")
    args = ap.parse_args()

    if args.bootstrap_from_existing:
        bootstrap_from_existing(
            args.manifest.resolve(),
            DEFAULT_ADDON,
            DEFAULT_TRUST,
            DEFAULT_BASE_TRUST,
            REPO_ROOT / ".cache/overlays",
        )
    else:
        assemble(args.manifest.resolve(), args.stage_nm_bundle, args.check_only)


if __name__ == "__main__":
    main()
