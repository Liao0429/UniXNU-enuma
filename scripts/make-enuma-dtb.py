#!/usr/bin/env python3
"""Build enuma board DTB from official vendor_boot blob0 + dtbo entry07.
Inputs are read-only official-package extracts; output stays in .cache (not git).
"""
import hashlib, pathlib, struct, subprocess, sys
root = pathlib.Path(sys.argv[1] if len(sys.argv)>1 else '.')
vb = root/'rom/extracted/vendor_boot.img'
entry = root/'firmware/dtbo/entry07.dtbo'
outdir = root/'work-enuma/.cache/firmware/dtb'
outdir.mkdir(parents=True, exist_ok=True)
d = vb.read_bytes()
ver, page, vrsize = struct.unpack_from('<I', d, 8)[0], struct.unpack_from('<I', d, 12)[0], struct.unpack_from('<I', d, 24)[0]
assert ver == 3, ver
dtbsize, = struct.unpack_from('<I', d, 2100)
off = page + ((vrsize + page - 1)//page)*page
magic, total = struct.unpack_from('>2I', d, off)
assert magic == 0xd00dfeed, hex(magic)
blob0 = d[off:off+total]
print('vendor_boot dtb_size', dtbsize, 'blob0', total, hashlib.sha256(blob0).hexdigest())
print('entry07', entry.stat().st_size, hashlib.sha256(entry.read_bytes()).hexdigest())
base = outdir/'vendor-boot-blob0.dtb'; base.write_bytes(blob0)
ov = outdir/'dtbo-entry07.dtbo'; ov.write_bytes(entry.read_bytes())
out = outdir/'sm8250-xiaomi-enuma.dtb'
subprocess.run(['fdtoverlay','-i',str(base),'-o',str(out),str(ov)], check=True)
print('out', out, out.stat().st_size, hashlib.sha256(out.read_bytes()).hexdigest())
