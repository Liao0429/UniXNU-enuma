#!/usr/bin/env python3
"""Generate Cs35l41HaloData.c from local stock CS35L41 WMFW/WMDR firmware.

No proprietary bytes are committed to git. If the local firmware directory is
missing, emits an empty stub (available = 0) so builds still succeed in bypass.
"""
import argparse
import struct
from pathlib import Path

AMPR_PREFIXES = ("BRH", "BLH", "BRL", "BLL", "TRH", "TLH", "TLL", "TRL")

MEMORY = {
    5: (0x02800000, 0x8000, 4),
    6: (0x03400000, 0x2000, 4),
    0x10: (0x03800000, 0x5000, 5),
    0x11: (0x02000000, 0x6000, 3),
    0x12: (0x02C00000, 0x1800, 3),
}


def read_str(buf: bytes, pos: int, nlen: int):
    length = int.from_bytes(buf[pos:pos + nlen], "little")
    pos += nlen
    text = buf[pos:pos + length].decode("ascii", errors="replace")
    pos += length + (-(length + nlen) % 4)
    return text, pos


def parse_wmfw(data: bytes):
    hdr_len, rev, core, ver, xm, ym, pm, zm = struct.unpack_from("<IHBBIIII", data, 4)
    if data[:4] != b"WMFW" or hdr_len != 40 or core != 4 or ver != 3:
        raise ValueError("Unsupported CS35L41 WMFW header")
    pos = hdr_len
    segments = []
    controls = {}
    while pos < len(data):
        off, length = struct.unpack_from("<II", data, pos)
        pos += 8
        kind, words = off >> 24, off & 0xFFFFFF
        body = data[pos:pos + length]
        pos += length
        if kind in MEMORY:
            base, span, stride = MEMORY[kind]
            byte_off = words * stride
            if kind in (0x11, 0x12):
                byte_off &= ~3
            if byte_off % 4 or length % 4 or byte_off + length > span:
                raise ValueError(f"WMFW segment out of bounds: kind={kind} off={byte_off} len={length}")
            segments.append((kind, base + byte_off, body))
        elif kind == 0xF2:
            p = 0
            alg, = struct.unpack_from("<I", body, p)
            p += 4
            _, p = read_str(body, p, 1)
            _, p = read_str(body, p, 2)
            cnt, = struct.unpack_from("<I", body, p)
            p += 4
            for _ in range(cnt):
                coff, ckind, csz = struct.unpack_from("<HHI", body, p)
                p += 8
                cb = body[p:p + csz]
                p += csz
                sname, _ = read_str(cb, 0, 1)
                controls[(alg, sname)] = (ckind, coff)
    return segments, controls


def parse_wmdr(data: bytes):
    if data[:4] != b"WMDR":
        raise ValueError("Unsupported CS35L41 WMDR magic")
    hdr_len, _, _ = struct.unpack_from("<III", data, 4)
    pos = hdr_len
    recs = []
    while pos < len(data):
        roff, rkind, ralg, rver, rrate, rsz = struct.unpack_from("<HHIIII", data, pos)
        pos += 20
        body = data[pos:pos + rsz]
        pos += rsz + (-rsz % 4)
        if rkind in MEMORY:
            recs.append((rkind, ralg, roff, body))
    return recs


def fmt_bytes(name: str, data: bytes) -> str:
    lines = [f"static const uint8_t {name}[{len(data)}] = {{"]
    for i in range(0, len(data), 16):
        chunk = ", ".join(f"0x{b:02x}" for b in data[i:i + 16])
        lines.append(f"    {chunk},")
    lines.append("};")
    return "\n".join(lines)


def emit_stub(out_path: Path):
    out_path.write_text(
        "// Auto-generated stub (no local CS35L41 Halo firmware found).\n"
        '#include "Cs35l41Halo.h"\n'
        "const struct cs35l41_halo_bundle enuma_cs35l41_halo_bundle = {0};\n"
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fw-dir", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()

    wmfw_path = args.fw_dir / "cs35l41-dsp1-spk-prot.wmfw"
    if not wmfw_path.is_file():
        emit_stub(args.out)
        print(f"CS35L41 Halo stub emitted (missing {wmfw_path})")
        return

    segments, controls = parse_wmfw(wmfw_path.read_bytes())

    def ctl_word(alg: int, name: str, default_w: int) -> int:
        val = controls.get((alg, name))
        return val[1] if val is not None else default_w

    halo_state_word = ctl_word(0x400A4, "HALO_STATE", 0x0)
    cspl_state_word = ctl_word(0xCD, "CSPL_STATE", 0x2)
    cspl_error_word = ctl_word(0xCD, "CSPL_ERRORNO", 0x3)
    cal_ambient_word = ctl_word(0xCD, "CAL_AMBIENT", 0x7)
    ch_bal_word = ctl_word(0xCD, "CH_BAL", 0x49)

    amp_bins = []
    for pfx in AMPR_PREFIXES:
        bp = args.fw_dir / f"{pfx}-cs35l41-dsp1-spk-prot.bin"
        if not bp.is_file():
            emit_stub(args.out)
            print(f"CS35L41 Halo stub emitted (missing {bp})")
            return
        amp_bins.append((pfx, parse_wmdr(bp.read_bytes())))

    parts = [
        "// Auto-generated from local stock enuma CS35L41 Halo DSP firmware. DO NOT COMMIT.",
        '#include "Cs35l41Halo.h"',
        "",
    ]

    seg_entries = []
    for i, (kind, reg, body) in enumerate(segments):
        arr = f"g_halo_seg_{i}"
        parts.append(fmt_bytes(arr, body))
        seg_entries.append(f"    {{ 0x{kind:02x}u, 0x{reg:08x}u, {arr}, sizeof({arr}) }},")

    parts.append("")
    parts.append("static const struct cs35l41_halo_seg g_halo_segs[] = {")
    parts.extend(seg_entries)
    parts.append("};")
    parts.append("")

    tuning_entries = []
    for aidx, (pfx, recs) in enumerate(amp_bins):
        rec_entries = []
        for ridx, (rkind, ralg, roff, body) in enumerate(recs):
            arr = f"g_halo_c_{aidx}_{ridx}"
            parts.append(fmt_bytes(arr, body))
            rec_entries.append(
                f"    {{ 0x{rkind:02x}u, 0x{ralg:x}u, 0x{roff:x}u, {arr}, sizeof({arr}) }},"
            )
        tarr = f"g_halo_t_{aidx}"
        parts.append(f"static const struct cs35l41_halo_coeff {tarr}[] = {{")
        parts.extend(rec_entries)
        parts.append("};")
        tuning_entries.append(f'    {{ "{pfx}", {tarr}, {len(rec_entries)}u }},')

    parts.append("")
    parts.append("static const struct cs35l41_halo_tuning g_halo_tunings[] = {")
    parts.extend(tuning_entries)
    parts.append("};")
    parts.append("")
    parts.append("const struct cs35l41_halo_bundle enuma_cs35l41_halo_bundle = {")
    parts.append("    .available = 1u,")
    parts.append(f"    .halo_state_word = 0x{halo_state_word:x}u,")
    parts.append(f"    .cspl_state_word = 0x{cspl_state_word:x}u,")
    parts.append(f"    .cspl_error_word = 0x{cspl_error_word:x}u,")
    parts.append(f"    .cal_ambient_word = 0x{cal_ambient_word:x}u,")
    parts.append(f"    .ch_bal_word = 0x{ch_bal_word:x}u,")
    parts.append("    .segs = g_halo_segs,")
    parts.append(f"    .seg_count = {len(seg_entries)}u,")
    parts.append("    .tunings = g_halo_tunings,")
    parts.append(f"    .tuning_count = {len(tuning_entries)}u,")
    parts.append("};")
    parts.append("")

    args.out.write_text("\n".join(parts))
    print(f"Generated {args.out}: segs={len(seg_entries)} tunings={len(tuning_entries)}")


if __name__ == "__main__":
    main()
