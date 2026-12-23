#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Idempotently add/replace or remove SLPI sensor firmware inside gpuaddon.bin (NGPUADD2).

Entries managed inside gpuaddon.bin (extracted under /private/var/ngpu/):
  - firmware/slpi/slpi.mbn        -> /private/var/ngpu/firmware/slpi/slpi.mbn
  - firmware/sensors/sensors.pack -> /private/var/ngpu/firmware/sensors/sensors.pack
"""
import argparse
import os
from pathlib import Path
import struct
import sys

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
sys.path.insert(0, str(SCRIPT_DIR / "icloud"))
import repack_icloud_addon as ria  # noqa: E402

DEFAULT_FIRMWARE_DIR = REPO_ROOT / ".cache/firmware/adreno"
DEFAULT_SLPI_DIR = REPO_ROOT / ".cache/firmware/slpi"

REL_SLPI_MBN = "firmware/slpi/slpi.mbn"
REL_SENSORS_PACK = "firmware/sensors/sensors.pack"
TARGET_RELS = {REL_SLPI_MBN, REL_SENSORS_PACK}

MAX_SLPI_MBN_BYTES = 24 * 1024 * 1024
MAX_SENSORS_PACK_BYTES = 4 * 1024 * 1024
MAX_SNSPACK_ENTRIES = 4096


def assert_no_duplicates(entries, context: str) -> None:
    rels = [rel for rel, _mode, _raw in entries]
    if len(rels) != len(set(rels)):
        seen = set()
        dups = []
        for rel in rels:
            if rel in seen:
                dups.append(rel)
            seen.add(rel)
        raise RuntimeError(f"Duplicate NGPUADD2 entries ({context}): {sorted(set(dups))}")


def validate_snspack(pack_raw: bytes, src: Path) -> int:
    if len(pack_raw) < 12 or len(pack_raw) > MAX_SENSORS_PACK_BYTES:
        raise ValueError(f"sensors.pack size out of bounds ({len(pack_raw)} bytes): {src}")
    if pack_raw[:8] != b"SNSPACK1":
        raise ValueError(f"Invalid SNSPACK1 magic in {src}")
    count = struct.unpack_from("<I", pack_raw, 8)[0]
    if count == 0 or count > MAX_SNSPACK_ENTRIES:
        raise ValueError(f"Invalid SNSPACK1 entry count {count} in {src}")
    at = 12
    for i in range(count):
        if at + 6 > len(pack_raw):
            raise ValueError(f"Truncated SNSPACK1 record header at index {i} in {src}")
        plen, dlen = struct.unpack_from("<HI", pack_raw, at)
        at += 6
        if plen == 0 or at + plen > len(pack_raw):
            raise ValueError(f"Invalid SNSPACK1 path_len={plen} at index {i} in {src}")
        path_b = pack_raw[at : at + plen]
        if path_b[0:1] != b"/" or b"\x00" in path_b:
            raise ValueError(f"Invalid SNSPACK1 path at index {i} in {src}")
        at += plen
        if dlen > len(pack_raw) - at:
            raise ValueError(f"SNSPACK1 data_len={dlen} exceeds blob at index {i} in {src}")
        at += dlen
    if at != len(pack_raw):
        raise ValueError(f"Trailing bytes in SNSPACK1 ({len(pack_raw) - at} B) in {src}")
    return count


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--firmware-dir", type=Path, default=DEFAULT_FIRMWARE_DIR,
                    help="Directory containing gpuaddon.bin (default: .cache/firmware/adreno)")
    ap.add_argument("--addon", type=Path, default=None,
                    help="Explicit path to gpuaddon.bin (overrides --firmware-dir)")
    ap.add_argument("--slpi-mbn", type=Path, default=DEFAULT_SLPI_DIR / "slpi.mbn",
                    help="Path to squashed slpi.mbn ELF (default: .cache/firmware/slpi/slpi.mbn)")
    ap.add_argument("--sensors-pack", type=Path, default=DEFAULT_SLPI_DIR / "sensors.pack",
                    help="Path to SNSPACK1 sensors.pack (default: .cache/firmware/slpi/sensors.pack)")
    ap.add_argument("--remove", action="store_true",
                    help="Remove SLPI firmware entries from gpuaddon.bin for instant rollback")
    ap.add_argument("--pack-only", action="store_true",
                    help="Add ONLY sensors.pack (82 KiB); SLPI ELF loads read-only from LUN 4 modem")
    ap.add_argument("--dry-run", action="store_true",
                    help="Validate inputs and NGPUADD2 layout without modifying gpuaddon.bin")
    args = ap.parse_args()

    addon_path = (args.addon if args.addon is not None else args.firmware_dir / "gpuaddon-nativemetal.bin").resolve()
    if not addon_path.is_file():
        raise FileNotFoundError(f"Missing gpuaddon.bin: {addon_path}")

    base_entries = ria.read_ngpuadd2(addon_path)
    assert_no_duplicates(base_entries, "input")
    kept_entries = [(rel, mode, raw) for rel, mode, raw in base_entries if rel not in TARGET_RELS]

    if args.remove:
        new_entries = kept_entries
        action = "REMOVED SLPI firmware"
    elif args.pack_only:
        sensors_pack = args.sensors_pack.resolve()
        if not sensors_pack.is_file():
            raise FileNotFoundError(f"Missing sensors.pack: {sensors_pack}")
        pack_raw = sensors_pack.read_bytes()
        pack_cnt = validate_snspack(pack_raw, sensors_pack)
        new_entries = kept_entries + [
            (REL_SENSORS_PACK, 0o644, pack_raw),
        ]
        action = f"ADDED SLPI pack-only ({REL_SENSORS_PACK}={len(pack_raw)} B/{pack_cnt} entries)"
    else:
        slpi_mbn = args.slpi_mbn.resolve()
        sensors_pack = args.sensors_pack.resolve()
        if not slpi_mbn.is_file():
            raise FileNotFoundError(f"Missing slpi.mbn: {slpi_mbn}")
        if not sensors_pack.is_file():
            raise FileNotFoundError(f"Missing sensors.pack: {sensors_pack}")

        mbn_raw = slpi_mbn.read_bytes()
        if len(mbn_raw) <= 4096 or len(mbn_raw) > MAX_SLPI_MBN_BYTES or mbn_raw[:4] != b"\x7fELF":
            raise ValueError(f"Invalid ELF slpi.mbn ({len(mbn_raw)} bytes): {slpi_mbn}")

        pack_raw = sensors_pack.read_bytes()
        pack_cnt = validate_snspack(pack_raw, sensors_pack)

        new_entries = kept_entries + [
            (REL_SLPI_MBN, 0o644, mbn_raw),
            (REL_SENSORS_PACK, 0o644, pack_raw),
        ]
        action = (f"ADDED SLPI firmware ({REL_SLPI_MBN}={len(mbn_raw)} B, "
                  f"{REL_SENSORS_PACK}={len(pack_raw)} B/{pack_cnt} entries)")

    assert_no_duplicates(new_entries, "output")

    if args.dry_run:
        print(f"[dry-run] {action}: entries {len(base_entries)} -> {len(new_entries)} ({addon_path})")
        return 0

    tmp_path = addon_path.with_name(f"{addon_path.name}.{os.getpid()}.tmp")
    try:
        ria.write_ngpuadd2(tmp_path, new_entries)
        verified = ria.read_ngpuadd2(tmp_path)
        assert_no_duplicates(verified, "verify")
        if len(verified) != len(new_entries):
            raise RuntimeError(f"Roundtrip count mismatch: {len(verified)} != {len(new_entries)}")
        os.replace(tmp_path, addon_path)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink()
        raise

    print(f"{action}: entries {len(base_entries)} -> {len(new_entries)}, "
          f"addon={addon_path.stat().st_size} B ({addon_path})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
