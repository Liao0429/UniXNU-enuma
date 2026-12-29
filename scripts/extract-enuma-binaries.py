#!/usr/bin/env python3
"""Extract Binaries/enuma vendor DXE + RawFiles from official enuma xbl.elf.

Source: rom/extracted/xbl.elf (Xiaomi OS1.0.3.0.TKZCNXM fastboot package).
Outer FV at 0x888b0 (len 0x270000) holds a gzip-compressed inner FV;
52 vendor modules named in enumaPkg/EnumaInputs/Vendor.dsc.inc plus the
11 FREEFORM raw files named in Include/RAW.inc are written to
repos/uefi-enuma/Binaries/enuma/ (git-ignored submodule content, never
committed). MODULE_TYPE comes from the PE32 subsystem (11=DXE_DRIVER,
12=DXE_RUNTIME_DRIVER, 10=UEFI_APPLICATION); FILE_GUID from the FFS header.
"""
import gzip, hashlib, json, pathlib, re, struct, sys, uuid

root = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else '.')
xbl = root / 'rom/extracted/xbl.elf'
uefi = root / 'repos/uefi-enuma'
out = uefi / 'Binaries/enuma'
d = xbl.read_bytes()
print('xbl.elf', len(d), hashlib.sha256(d).hexdigest())

# Outer FV -> FV_IMAGE file -> GUID-defined (gzip) section -> inner FV
fv = d.find(b'_FVH') - 40
flen, = struct.unpack_from('<Q', d, fv + 32)
hdrlen, = struct.unpack_from('<H', d, fv + 48)
inner = None
pos = fv + hdrlen
while pos + 24 <= fv + flen:
    typ = d[pos + 18]
    size = d[pos + 20] | d[pos + 21] << 8 | d[pos + 22] << 16
    if size < 24:
        break
    if typ == 0x0b:  # FV_IMAGE
        sp = pos + 24
        ssize = d[sp] | d[sp + 1] << 8 | d[sp + 2] << 16
        assert d[sp + 3] == 0x02, 'expected GUID-defined section'
        doff, = struct.unpack_from('<H', d, sp + 20)
        inner = gzip.decompress(d[sp + doff:sp + ssize])
    pos += (size + 7) & ~7
assert inner, 'inner FV not found'
base = inner.find(b'_FVH') - 40
flen, = struct.unpack_from('<Q', inner, base + 32)
hdrlen, = struct.unpack_from('<H', inner, base + 48)
print('inner FV base', base, 'len', hex(flen), hashlib.sha256(inner).hexdigest())

mods, raws = {}, {}
pos = base + hdrlen
while pos + 24 <= base + flen:
    if inner[pos:pos + 24] == b'\xff' * 24:
        break
    guid = str(uuid.UUID(bytes_le=inner[pos:pos + 16]))
    size = inner[pos + 20] | inner[pos + 21] << 8 | inner[pos + 22] << 16
    if size < 24:
        break
    ui, pe, depex, raw = '', None, None, None
    sp = pos + 24
    while sp + 4 <= pos + size:
        ssize = inner[sp] | inner[sp + 1] << 8 | inner[sp + 2] << 16
        styp = inner[sp + 3]
        if ssize < 4 or sp + ssize > pos + size + 4:
            break
        body = inner[sp + 4:sp + ssize]
        if styp == 0x15:
            ui = body.decode('utf-16le', 'replace').rstrip('\x00')
        elif styp == 0x10:
            pe = body
        elif styp == 0x13:
            depex = body
        elif styp == 0x19:
            raw = body
        sp += (ssize + 3) & ~3
    if ui and pe:
        mods[ui] = (guid, pe, depex)
    if raw is not None:
        raws[guid] = (ui, raw)
    pos += (size + 7) & ~7
print('ffs modules', len(mods), 'raw files', len(raws))

vendor_inc = (uefi / 'Platforms/Xiaomi/enumaPkg/EnumaInputs/Vendor.dsc.inc').read_text()
want = re.findall(r'Binaries/enuma/([^/]+)/', vendor_inc)
missing = [w for w in want if w not in mods]
assert not missing, f'missing vendor modules: {missing}'

raw_inc = (uefi / 'Platforms/Xiaomi/enumaPkg/Include/RAW.inc').read_text()
raw_want = re.findall(r'FILE FREEFORM = ([0-9A-Fa-f-]+).*?SECTION RAW = Binaries/enuma/RawFiles/(\S+)',
                      raw_inc, re.S)
manifest = {'source': 'rom/extracted/xbl.elf', 'source_sha256': hashlib.sha256(d).hexdigest(),
            'modules': {}, 'rawfiles': {}}
SUBSYS = {10: 'UEFI_APPLICATION', 11: 'DXE_DRIVER', 12: 'DXE_RUNTIME_DRIVER'}
for name in want:
    guid, pe, depex = mods[name]
    peoff, = struct.unpack_from('<I', pe, 0x3c)
    subsys, = struct.unpack_from('<H', pe, peoff + 24 + 68)
    mdir = out / name
    mdir.mkdir(parents=True, exist_ok=True)
    (mdir / f'{name}.efi').write_bytes(pe)
    lines = ['[Defines]',
             '  INF_VERSION                    = 0x0001001B',
             f'  BASE_NAME                      = {name}',
             f'  FILE_GUID                      = {guid.upper()}',
             f'  MODULE_TYPE                    = {SUBSYS[subsys]}',
             '  VERSION_STRING                 = 1.0',
             '  ENTRY_POINT                    = EfiEntry',
             '',
             '[Binaries.AARCH64]']
    if depex:
        (mdir / f'{name}.depex').write_bytes(depex)
        lines.append(f'  DXE_DEPEX|{name}.depex|*')
    lines += [f'  PE32|{name}.efi|*', '', '[Depex]', '  TRUE', '']
    (mdir / f'{name}.inf').write_text('\n'.join(lines))
    manifest['modules'][name] = {'guid': guid, 'module_type': SUBSYS[subsys],
                                 'efi_bytes': len(pe), 'efi_sha256': hashlib.sha256(pe).hexdigest(),
                                 'depex_bytes': len(depex) if depex else 0}
for guid, fname in raw_want:
    g = guid.lower()
    assert g in raws, f'raw {fname} {g} missing'
    ui, raw = raws[g]
    assert ui == fname, (ui, fname)
    rdir = out / 'RawFiles'
    rdir.mkdir(parents=True, exist_ok=True)
    (rdir / fname).write_bytes(raw)
    manifest['rawfiles'][fname] = {'guid': g, 'bytes': len(raw),
                                   'sha256': hashlib.sha256(raw).hexdigest()}
mpath = root / 'work-enuma/.cache/firmware/binaries-enuma-manifest.json'
mpath.parent.mkdir(parents=True, exist_ok=True)
mpath.write_text(json.dumps(manifest, indent=2) + '\n')
print(f'wrote {len(want)} modules + {len(raw_want)} rawfiles -> {out}')
print('manifest', mpath)
