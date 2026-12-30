#!/usr/bin/env python3
"""Relate actual guest consoles to build reports and verify native XNU diagnostic literals."""
import argparse
import hashlib
import json
import re
import struct
from pathlib import Path

home = Path.home()
root = home/'phase2'
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('output',type=Path)
args = parser.parse_args()
if not __debug__:
    raise RuntimeError('Assertions required')

def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()

def read(p):
    return json.loads(p.read_text())

def text(p):
    return p.read_text(errors='replace') if p.is_file() else ''

def correct_format(record,info):
    address = int(info['format_address'],16)
    if not address:
        return None
    layout = record['statistics']['segment_layout']
    ro = layout['__NATIVE_RODATA']
    off = address-int(ro['new'],16)
    if not 0<=off<int(ro['size'],16):
        return None
    # fileset_layout.py uses 16 KiB placement for __NATIVE_RODATA in this pinned version.
    split = int(ro['split_off'],16)
    orig = off+split-(split%0x4000)
    assert orig>=split
    with Path(record['native']).open('rb') as f:
        f.seek(orig)
        literal,end,_ = f.read(4096).partition(b'\0')
    if not end or not literal or not all(x in b'\n\t\r' or 32<=x<127 for x in literal):
        return None
    with Path(record['output']).open('rb') as f:
        f.seek(address-int(record['collection_base'],16))
        assert f.read(len(literal)+1)==literal+b'\0'
    return literal.decode('ascii')

images = {}
for audit in sorted(root.glob('r*/audit.json')):
    a = read(audit)
    rid = a['run']
    images[a['prelink_sha256']] = (rid,'collection')
    images[a['native_sha256']] = (rid,'native')
review = {}
for run in sorted((root/'boot').glob('b*')):
    if not run.is_dir():
        continue
    n = run.name[1:]
    log = home/'logs'/('armvirt-boot-'+n+'.log')
    console = text(log)
    code = int(log.with_suffix('.rc').read_text())
    if not (run/'inputs.json').is_file():
        # The first two minimal emulator builds had no VVFAT protocol.
        assert code!=0 and "Unknown protocol 'fat'" in console
        assert all(p.name=='exceptions.log' and p.stat().st_size==0 for p in run.iterdir())
        kernel = sha(root/'esp'/run.name/'EFI/UniXNU/Payloads/kernel.macho')
        rid, kind = images[kernel]
        review[run.name] = dict(run=rid,mode=kind,kernel_sha256=kernel,exit=code,
            loader_handoff=False,desktop=False,status='emulator-setup-failed-vvfat')
        print(run.name,rid,kind,code,'emulator setup failed before boot: VVFAT',flush=True)
        continue
    cfg = read(run/'inputs.json')
    assert not cfg['system_volume'] and not cfg['data_volume']
    kernel = cfg['hashes']['EFI/UniXNU/Payloads/kernel.macho']
    rid, kind = images[kernel]
    uart = text(run/'uart.log')
    stages = [s for s in text(run/'progress.log').splitlines() if s.strip()]
    messages = text(run/'messages.log')
    observed = re.search(r'Darwin Kernel Version [^\r\n]+',messages)
    record = dict(run=rid,mode=kind,kernel_sha256=kernel,exit=code,
                  loader_handoff='inputs validated; exiting boot services' in uart,
                  uart_bytes=(run/'uart.log').stat().st_size,
                  received_keyboard='QMP sent Return to UEFI menu' in console,
                  kernel_version=observed[0] if observed else None,stage=stages[-1] if stages else None,
                  skywalk_mask_passed=bool(re.search(r'Skywalk: memcmp mask \.\.\.\s*(?:\[[^\]]+\]:\s*)?PASSED',messages)),
                  apfs_started='load: com.apple.filesystems.apfs' in messages,
                  cpus_online=sorted(set(int(i) for i in re.findall(r'arm_cpu_init\(\): cpu (\d+) online',messages))),
                  waiting_for_media=next((line for line in messages.splitlines() if 'Waiting on ' in line and 'IOMedia' in line),None),
                  reboot='MACH Reboot' in messages,system_volume=False,data_volume=False,desktop=False)
    if cfg.get('root_match') and cfg.get('hardware'):
        hw=cfg['hardware']
        record['vcpus']=hw['cpus']
        record['timer_hz']=hw.get('timer_hz')
        interrupts = text(run/'exceptions.log')
        record['irq_cpus']=sorted(set(int(i) for i in re.findall(r'\[IRQ\] on CPU (\d+)',interrupts)))
        if hw.get('timer_hz'):
            assert 'Verified CPU counters (Hz) '+str([hw['timer_hz']]*hw['cpus']) in console
    if (run/'debugger.json').is_file():
        info = read(run/'debugger.json')
        obj = read(root/rid/'native/prelink.json')
        assert obj['candidate_sha256']==kernel
        record['panic_caller'] = info['caller']
        literal = correct_format(obj,info)
        if literal:
            record['native_xnu_format'] = literal
            if info.get('format')!=literal:
                record['correction'] = 'Recomputed from verified native C string with original section alignment. The raw QMP diagnostic was incomplete or misaligned.'
            if int(n)>=18:
                assert info.get('format')==literal,(n,info.get('format'),literal)
    if (run/'result.json').is_file():
        report = read(run/'result.json')
        assert not report['desktop_verified'] and not report['tablet_qualified']
        assert report['firmware_handoff']==record['loader_handoff']
        assert report['exit']==code and code!=0
        record['status']=report['status']
        if record['status']=='waiting-for-profile-root':
            profile = read(root/rid/'native/status.json')['board']
            expected = profile['root']['os_volume_uuid']
            assert expected==profile['payload']['adt']['root_match_volume_uuid']==cfg['root_match']==report['requested_os_uuid']
            assert expected in record['waiting_for_media'] and record['apfs_started'] and record['skywalk_mask_passed']
            assert not record['reboot'] and int(record['panic_caller'],16)==0
            assert record['stage'].endswith('calling setconf')
            record['expected_volume_uuid']=expected
    elif int(n)>=22:
        assert code!=0 and 'Enable PNG support with libpng for screendump' in console
        assert not record['loader_handoff'] and not stages
        record['status']='capture-failed-before-handoff'
    for screen in run.glob('*.png'):
        assert f'SCREEN {screen.name} {sha(screen)}' in console
    print(run.name,rid,kind,code,record['stage'],record.get('native_xnu_format','').strip()[:120],flush=True)
    review[run.name]=record

def paired_settings(n):
    test = root/'boot'/n
    cfg = read(test/'inputs.json')
    command = list(cfg['command'])
    qemu = Path(command[0])
    assert cfg['hashes'].pop(qemu.name)==sha(qemu)
    adt = root/'esp'/n/'EFI/UniXNU/Payloads/kernel.macho.adt'
    assert cfg['hashes'].pop('EFI/UniXNU/Payloads/kernel.macho.adt')==sha(adt)
    data = adt.read_bytes()
    seed = struct.pack('<32sI',b'random-seed',256)
    assert data.count(seed)==1
    offset = data.index(seed)+len(seed)
    rest = data[:offset]+data[offset+256:]
    assert cfg['hardware'].pop('fdt_sha256')==sha(root/'esp'/(n+'.virt.dtb'))
    cfg['command'] = [x.replace('/boot/'+n+'/','/boot/RUN/').replace('/esp/'+n,'/esp/RUN') for x in command[1:]]
    cfg['device_tree'] = [x.replace('/esp/'+n+'/','/esp/RUN/').replace('/esp/'+n+'.virt.dtb','/esp/RUN.virt.dtb')
                          for x in cfg['device_tree']]
    return cfg,rest

for a,b in [('b37','b38'),('b44','b45')]:
    if b in review:
        first,left=paired_settings(a)
        second,right=paired_settings(b)
        assert first==second and left==right,(a,b,[k for k in first if first[k]!=second[k]])
        print(a,b,'same devices, kernel, EFI, arguments, timebase and Apple DT except entropy; separate QEMU builds')
with args.output.open('x') as stream:
    json.dump(review,stream,indent=2)
    stream.write('\n')
