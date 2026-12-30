#!/usr/bin/env python3
"""Isolated macOS 26C5035r boot experiment with three authenticated images and one new Data overlay."""
import argparse
import errno
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import socket
import struct
import subprocess
import sys
import threading
import time
import tomllib
import vm_media

def display_options(configured,scale=None):
    prefixes=('offline-mobile-graphics-load=', 'offline-legacy-', 'offline-hid-', 'vsync=', 'vsync-fixed=')
    params=[x for x in configured if x.startswith(prefixes)]
    if not {'offline-legacy-gop=1','offline-legacy-register=1','offline-hid-input=1','offline-hid-home=1'}<=set(params):
        raise ValueError('Missing GOP or HID policy')
    if scale is not None:
        key='offline-legacy-unit-scale='
        indices=[i for i,x in enumerate(params) if x.startswith(key)]
        if len(indices)!=1 or scale not in (1,2,3):
            raise ValueError('Expected exactly one valid display scale')
        params[indices[0]]=key+str(scale)
    return params


def simulator_options(configured,fileset):
    """Select the board's existing simulator backend on an empty VM with no SEP device."""
    if ('com.apple.driver.AppleCredentialManager' not in fileset or
            'com.apple.driver.AppleSEPManager' in fileset):
        raise ValueError('Not the macOS virtual platform')
    supported=[x for x in configured if x.startswith('acm_fastsim=')]
    if supported!=['acm_fastsim=1']:
        raise ValueError('The board does not define this simulator backend')
    return supported


def digest(path):
    with path.open('rb') as file:
        return hashlib.file_digest(file, 'sha256').hexdigest()


def qmp(stream, op, **kw):
    stream.write((json.dumps({'execute':op,'arguments':kw})+'\n').encode())
    while True:
        data = json.loads(stream.readline())
        if 'return' in data:
            return data['return']
        if 'error' in data:
            raise RuntimeError(data['error'])


def screenshot(stream, out):
    qmp(stream, 'screendump', filename=str(out), format='png')
    print(f'SCREEN {out.name} {digest(out)}', flush=True)


def kernel_console(stream, record, run, kernel, trace=None):
    """Read only the named development-kernel log buffers. No writes or RAM dumps."""
    native = Path(record['native'])
    if digest(native) != record['inputs']['native_sha256']:
        raise ValueError('Symbol source changed')
    data = record['statistics']['segment_layout']['__DATA']
    old, new, size = (int(data[key], 16) for key in ('old', 'new', 'size'))
    limits = {'_early':8192, '_early_len':4, '_msgbuf':24, '_smsg_bufc':131072,
              '_boot_progress_panic_text':256, '_debugger_panic_caller':8, '_debugger_panic_str':8}
    symbols = {}
    if trace:
        limits['ipv6_mask'] = 80
        symbols['ipv6_mask'] = trace['mask']
    for row in subprocess.check_output(['llvm-nm','-nm',native],text=True).splitlines():
        fields = row.split()
        if len(fields)<4 or fields[-1] not in limits or not fields[1].startswith('(__DATA,'):
            continue
        key = fields[-1]
        addr = int(fields[0], 16) - old
        if key in symbols or not 0 <= addr <= size - limits[key]:
            raise ValueError(f'Invalid log symbol {key}')
        symbols[key] = new + addr

    def read(name, count, start=0):
        if not 0 <= start <= start+count <= limits[name]:
            raise ValueError('Invalid log bounds')
        buf = bytearray()
        for off in range(0,count,1024):
            n = min(1024, count-off)
            cmd = f'x /{n}xb 0x{symbols[name]+start+off:x}'
            result = qmp(stream, 'human-monitor-command', **{'command-line':cmd})
            chunk = bytes(int(x,16) for x in re.findall(r'\b0x([0-9a-fA-F]{2})\b',result))
            if len(chunk)!=n:
                raise ValueError(f'Log buffer {name} unavailable at current CPU state')
            buf.extend(chunk)
        return bytes(buf)

    def save(name, value):
        value = value.strip(b'\0')
        if any(c<32 and c not in b'\r\n\t\x1b' for c in value):
            raise ValueError(f'Unexpected non-text content in {name}')
        (run/name).write_bytes(value)
        print(f'KERNEL {name} {len(value)} bytes',flush=True)

    qmp(stream, 'stop')
    try:
        if trace:
            mask = read('ipv6_mask',80)
            print('XNU IPv6 mask in memory matches source:',mask==b'\xff'*40+bytes(40),
                  'byte 40 is zero:',mask[40]==0,flush=True)
        for part in ('progress', 'panic', 'messages', 'debugger'):
            try:
                if part=='progress':
                    length, = struct.unpack('<I',read('_early_len',4))
                    save('progress.log',read('_early', length))
                elif part=='panic':
                    save('panic.log',read('_boot_progress_panic_text',256).partition(b'\0')[0])
                elif part=='debugger':
                    caller, = struct.unpack('<Q',read('_debugger_panic_caller',8))
                    address, = struct.unpack('<Q',read('_debugger_panic_str',8))
                    info = dict(caller=hex(caller),format_address=hex(address))
                    print(f'KERNEL debugger caller ELR 0x{caller:x}',flush=True)
                    # Resolve only the constant C string in this build's own open-source
                    # XNU. Do not follow pointers into arbitrary guest memory.
                    ro = record['statistics']['segment_layout']['__NATIVE_RODATA']
                    # The emitter copies the first section at its original offset in a 16 KiB
                    # placement page, which differs from XNU's 4 KiB runtime page size.
                    start = int(ro['old'],16) - (int(ro['split_off'],16) % 0x4000)
                    pos = address - int(ro['new'],16) + start
                    sections = subprocess.check_output(['llvm-objdump','--macho','--section-headers',native],text=True)
                    for line in sections.splitlines():
                        f = line.split()
                        if len(f)<5 or f[1]!='__cstring':
                            continue
                        base,length = int(f[3],16),int(f[2],16)
                        if not base<=pos<base+length:
                            continue
                        with native.open('rb') as src:
                            src.seek(pos-int(record['statistics']['segment_layout']['__TEXT']['old'],16))
                            text,stop,_ = src.read(min(4096,base+length-pos)).partition(b'\0')
                        if not stop:
                            raise ValueError('Unterminated or overlong native panic format')
                        with kernel.open('rb') as fileset:
                            fileset.seek(address - int(record['collection_base'],16))
                            if fileset.read(len(text)+1)!=text+b'\0':
                                raise ValueError('Panic format differs from the native XNU build')
                        if stop and text and all(x in b'\t\r\n' or 32<=x<127 for x in text):
                            info['format'] = text.decode('ascii')
                    (run/'debugger.json').write_text(json.dumps(info,indent=2)+'\n')
                else:
                    magic, count, idx, _, ptr = struct.unpack('<4IQ',read('_msgbuf',24))
                    if magic!=0x063061 or ptr!=symbols['_smsg_bufc'] or not 0<=idx<count<=limits['_smsg_bufc']:
                        raise ValueError('XNU static console layout unavailable')
                    tail = read('_smsg_bufc',count-idx,idx).lstrip(b'\0')
                    save('messages.log',tail+read('_smsg_bufc',idx))
            except (KeyError,ValueError) as e:
                print(f'KERNEL {part}: {e}',flush=True)
    finally:
        qmp(stream, 'cont')


def virtual_devices(a, cmd, env, dt, dest):
    """Describe the actual GIC, PL011 and VirtIO resources. No SM8550 UFS on virt."""
    sys.path.insert(0, str(a.core.resolve()/'scripts'))
    from unixnu.devicetree import node, read_fdt, registers
    fdt = a.esp.resolve().parent/(a.esp.name+'.virt.dtb')
    if fdt.exists() or fdt.is_relative_to(a.run.resolve()):
        raise ValueError('Use a new FDT outside the log directory')
    config = cmd[:]
    index = config.index('-M')+1
    config[index] += ',dumpdtb='+str(fdt)
    config[config.index('-serial')+1] = 'null'
    i = config.index('-qmp')
    config = config[:i]+config[i+2:]
    subprocess.run(config,env=env,check=True,timeout=45)
    root = read_fdt(fdt.read_bytes())
    def named(compat):
        return [n for n in root.walk() if n.enabled() and compat in n.strings('compatible')]
    [intc] = named('arm,gic-v3')
    [uart] = named('arm,pl011')
    if (registers(intc)!=[(0x8000000,0x10000),(0x80a0000,0xf60000)] or
            registers(uart)!=[(0x9000000,0x1000)] or len(named('arm,cortex-a710'))!=a.cpus or
            not named('arm,armv8-timer') or not named('linux,dummy-virt') or
            any('ufs' in c for n in root.walk() for c in n.strings('compatible'))):
        raise ValueError('Unexpected QEMU CPU, GIC, timer, platform, UART or UFS configuration')
    # The pinned make-dt fixture adds two dummy storage nodes. The production
    # virtual machine has neither. Identify both by their complete encoding.
    dt += ['--virtio-mmio-fdt',str(fdt)]
    subprocess.run(dt,check=True)
    fixture = dest.read_bytes()
    extras = (node('ufshc',[('compatible',b'qcom,sm8550-ufshc\0'),
                            ('reg',struct.pack('<2Q',0x03ff0000,0x3000))]) +
              node('ufsphy',[('compatible',b'qcom,sm8550-qmp-ufs-phy\0'),
                             ('reg',struct.pack('<2Q',0x03fe0000,0x2000))]))
    if fixture.count(extras)!=1:
        raise ValueError('Unexpected storage fixture')
    serial = node('uart',[('compatible',b'arm,pl011\0'),('AAPL,phandle',struct.pack('<I',1)),
                          ('reg',struct.pack('<QQ',0x1000000,0x1000))])
    virtio = len(named('virtio,mmio'))
    prefix = node('arm-io',[('device_type',b'qemu-virt\0'),
                            ('#address-cells',struct.pack('<I',2)),('#size-cells',struct.pack('<I',2)),
                            ('ranges',struct.pack('<QQQ',0,0x8000000,0x4000000))])
    before = struct.pack('<II',5,3+virtio)+prefix[8:]
    after = struct.pack('<II',5,2+virtio)+prefix[8:]
    if fixture.count(before)!=1 or fixture.index(before)>=fixture.index(extras):
        raise ValueError('Unexpected arm-io fixture')
    final = fixture.replace(before,after).replace(extras,serial)
    if b'qcom,' in final or final.count(b'virtio,mmio\0')!=virtio or virtio<1:
        raise ValueError('Inconsistent hardware nodes')
    # XNU's DEVELOPMENT build consumes an explicit u32 even on a CPU without
    # Apple CTRR. Only describe the actual Linux dummy-virt/Cortex-A710 above.
    # The hardware board tree and the kernel assertions remain untouched.
    key = 'kernel-ctrr-to-be-enabled'
    if key.encode() in final or any('ctrr' in c for n in root.walk() for c in n.strings('compatible')):
        raise ValueError('Unexpected text protection hardware or existing property')
    count = 11 + int(a.profile_root)
    chosen = struct.pack('<II',count,2)+node('chosen')[8:]
    actual = struct.pack('<II',count+1,2)+node('chosen',[(key,struct.pack('<I',0))])[8:]
    if final.count(chosen)!=1:
        raise ValueError('Unexpected chosen node in pinned make-dt profile')
    final = final.replace(chosen,actual)
    # The QEMU fixture defaults to 62.5 MHz. Re-encode only this property
    # for each CPU when running the same timer at a different frequency.
    def timer(hz):
        return struct.pack('<32sII',b'timebase-frequency',4,hz)
    if final.count(timer(62500000))!=a.cpus:
        raise ValueError('Unexpected QEMU timebase records')
    final = final.replace(timer(62500000),timer(a.counter_hz))
    dest.write_bytes(final)
    return dict(fdt_sha256=digest(fdt),gic=registers(intc),pl011=registers(uart),virtio_mmio=virtio,
                cpu='arm,cortex-a710',cpus=a.cpus,ufs=False,apple_ctrr_hardware=False,
                timer_hz=a.counter_hz)


def skywalk_probe(record):
    """Restrict TCG tracing to a call and return within XNU's own network self-test."""
    src = Path(record['native'])
    if digest(src)!=record['inputs']['native_sha256']:
        raise ValueError('Network test symbols changed')
    wanted = {'_skywalk_memcmp_mask_self_tests', '_skywalk_memcmp_mask_self_tests.ipv6_m',
              '_os_memcmp_mask_64B'}
    symbols = {r.split()[-1]:int(r.split()[0],16)
               for r in subprocess.check_output(['llvm-nm','-n',src],text=True).splitlines()
               if r.split() and r.split()[-1] in wanted}
    sky = symbols['_skywalk_memcmp_mask_self_tests']
    compare = symbols['_os_memcmp_mask_64B']
    data = record['statistics']['segment_layout']
    delta = int(data['__TEXT_EXEC']['new'],16)-int(data['__TEXT_EXEC']['old'],16)
    ro = data['__NATIVE_RODATA']
    mask = symbols['_skywalk_memcmp_mask_self_tests.ipv6_m']
    with src.open('rb') as f:
        f.seek(mask-int(data['__TEXT']['old'],16))
        if f.read(80)!=b'\xff'*40+bytes(40):
            raise ValueError('Unexpected network mask')
    mask += int(ro['new'],16)-int(ro['old'],16)+int(ro['split_off'],16)%0x4000
    dis = subprocess.check_output(['llvm-objdump','-d',f'--start-address={sky}',
                                   f'--stop-address={sky+0x1800}',src],text=True)
    call = next(int(x.split(':')[0],16) for x in dis.splitlines()
                if re.search(r'\bbl\s+0x[0-9a-f]+ <_os_memcmp_mask_64B>',x))
    return dict(call=compare+delta,after=call+delta+4,mask=mask)


def log_skywalk_results(stream,run,trace):
    # Only retain the matching XNU networking test results. Never save a CPU dump.
    results = []
    row = {}
    entries = returns = 0
    for raw in stream:
        if b'PC=' in raw:
            row = {}
        row.update({name:int(x,16) for name,x in re.findall(r'(PC|X00|X02|X20|X30)=([0-9a-f]+)',raw.decode('ascii'))})
        if b'PSTATE=' not in raw:
            continue
        if row.get('PC')==trace['call']:
            entries += 1
            if row.get('X30')==trace['after'] and len(results)<80:
                results.append({'index':len(results), 'correct_mask':row['X02']==trace['mask']})
        elif row.get('PC')==trace['after']:
            returns += 1
            if results:
                results[-1]['simd_nonzero'] = bool(row['X00'] & 0xffffffff)
    print('Network trace calls/returns',entries,returns,flush=True)
    (run/'ipv6.json').write_text(json.dumps(results,indent=2)+'\n')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--arm', type=Path, required=True, help='root of unpacked Ubuntu qemu-system-arm packages')
    p.add_argument('--emulator',type=Path,help='separate QEMU binary for a scheduler comparison')
    p.add_argument('--efi', type=Path, required=True, help='directory containing built package/ and build/DarwinBoot/')
    p.add_argument('--core', type=Path, required=True, help='matching UniXNU checkout')
    p.add_argument('--kernel', type=Path, required=True)
    p.add_argument('--record', type=Path, required=True)
    p.add_argument('--control-native', action='store_true', help='explicitly test the separate non-prelinked control')
    p.add_argument('--run', type=Path, required=True, help='new directory for text and screenshots')
    p.add_argument('--esp', type=Path, required=True, help='separate new temporary ESP outside --run')
    p.add_argument('--memory', type=int, default=2048, choices=(4096,6144,8192))
    p.add_argument('--window', type=int, default=768, help='UEFI allocation, in MiB')
    p.add_argument('--cpus', type=int, default=1, choices=(1,2,4,8))
    p.add_argument('--cpu', default='cortex-a710', choices=('cortex-a710','max','cortex-a72'))
    p.add_argument('--counter-hz', type=int, choices=(62500000,24000000),default=62500000,
                   help='emulated ARM generic timer and matching CPU device tree timebase')
    p.add_argument('--timeout', type=int, default=120)
    p.add_argument('--preemption-scale', type=int, choices=(1,3,4,8,16,32),default=1)
    p.add_argument('--interrupt-scale', type=int, choices=(1,3,4,8,16,32,64),default=1)
    p.add_argument('--gop', action='store_true',help='enable the staged GOP framebuffer and Mac HID reports')
    p.add_argument('--gop-scale', type=int, choices=(1,2,3),help='scanout pixels per logical point for this VM only')
    p.add_argument('--board-simulator',action='store_true',help='use the matching board profile for the isolated virtual machine')
    p.add_argument('--virtual-platform',action='store_true',help='provide local QEMU identity fields for the platform UUID')
    p.add_argument('--seed',choices=('01','02'),default='01',help='independently audited Data template version')
    p.add_argument('--fork-store',metavar='SESSION',help='resume a private copy of a previously finished overlay')
    p.add_argument('--mount-check',metavar='OWNER_BUILD',help='board APFS mount phases for the kernel-mounted Data layout')
    p.add_argument('--log-exec',action='store_true',help='trace process activation/exit status on this isolated test')
    p.add_argument('--exceptions', action='store_true', help='collect QEMU exception transitions')
    p.add_argument('--kernel-console', action='store_true', help='read XNU static console at timeout (prelinked only)')
    p.add_argument('--virt-devices', action='store_true', help='use real QEMU resources without dummy UFS nodes')
    p.add_argument('--profile-root', action='store_true', help='use the actual profile root selector and original system volumes')
    p.add_argument('--text-console', action='store_true', help='mirror XNU vc-text on the UEFI framebuffer')
    p.add_argument('--icount', action='store_true', help='use QEMU virtual time at one ns per guest instruction')
    p.add_argument('--trace-skywalk', action='store_true', help='observe the XNU IPv6 mask self-test result')
    a = p.parse_args()
    if a.gop_scale is not None and not a.gop:
        p.error('--gop-scale requires --gop')
    if a.board_simulator and (not (a.gop and a.virt_devices and a.profile_root and a.mount_check)
                              or a.control_native or a.seed!='02'):
        p.error('--board-simulator requires the audited test guest')
    vm_media.check_source_profile(a.fork_store,a.virtual_platform,a.board_simulator)
    if not a.virt_devices and a.counter_hz!=62500000:
        p.error('A non-default counter requires the QEMU hardware tree')
    if a.profile_root and (not a.virt_devices or a.control_native):
        p.error('The root selector test requires QEMU hardware and a prelinked kernel')
    arm = a.arm.resolve()/'usr'
    code = arm/'share/AAVMF/AAVMF_CODE.fd'
    qemu = a.emulator.resolve() if a.emulator else arm/'bin/qemu-system-aarch64'
    if not qemu.is_file() or not os.access(qemu,os.X_OK):
        p.error('QEMU executable unavailable')
    run = a.run.resolve()
    esp = a.esp.resolve()
    if run == esp or esp.is_relative_to(run) or run.is_relative_to(esp):
        p.error('Keep ESP inputs separate from evidence')
    record = json.loads(a.record.read_text())
    if a.control_native:
        valid = (record.get('format')=='MH_EXECUTE' and record.get('prelink_skipped') is True
                 and record.get('candidate_sha256')==record.get('native_sha256'))
    else:
        valid = (record.get('format')=='MH_FILESET' and record.get('mapping_complete') is True
                 and record.get('allow_missing') is False and record.get('candidate_written') is True)
    if not valid or digest(a.kernel)!=record.get('candidate_sha256'):
        p.error('Input kernel or prelink record mismatch')
    run.mkdir(parents=True)
    esp.mkdir(parents=True)
    boot = esp/'EFI/BOOT'
    boot.mkdir(parents=True)
    payload = esp/'EFI/UniXNU/Payloads'
    payload.mkdir(parents=True)
    shutil.copyfile(a.efi/'package/Build/Out/AARCH64-DEBUG/UniXNU.efi',boot/'BOOTAA64.EFI')
    shutil.copyfile(a.efi/'build/DarwinBoot/DEBUG_CLANGPDB/AARCH64/DarwinBoot.efi',payload/'DarwinBoot.efi')
    # Prelinked comparison images are immutable during a run. A guest-local
    # link keeps repeated read-only, log-only tests from duplicating the image.
    try:
        os.link(a.kernel.resolve(),payload/'kernel.macho')
    except OSError as e:
        if e.errno!=errno.EXDEV:
            raise
        shutil.copyfile(a.kernel,payload/'kernel.macho')
    if digest(payload/'kernel.macho') != record['candidate_sha256']:
        raise RuntimeError('Copied kernel does not match')
    path = a.core/'profiles/os/macos-27.3-26C5035r/profile.toml'
    profile = tomllib.loads(path.read_text())
    media = vm_media.mount_inputs(a,profile,payload)
    chosen = profile['adt']['chosen']['string']
    if (profile['ipsw']['build']!='26C5035r' or chosen['osenvironment']!='main'
            or chosen['crypto-hash-method']!='sha2-384'):
        raise ValueError('Expected the pinned enuma macOS 27.3 profile')
    print('macOS profile',path,digest(path),flush=True)
    dt = ['python3','-B',str(a.core/'scripts/qemu-entry/make-dt.py'),'--armvirt','--armcpu',
          '--qemu-accel','tcg','--qemu-vmm-present','--nvram-proxy','--osenvironment',chosen['osenvironment'],
          '--crypto-hash-method',chosen['crypto-hash-method'],
          '--dram-size',str(a.memory<<20),'--smp',str(a.cpus),'--owned-memory-size',str(a.window<<20),
          '--output',str(payload/'kernel.macho.adt')]
    expected_uuid = None
    if a.profile_root:
        expected_uuid = profile['payload']['adt']['root_match_volume_uuid']
        if expected_uuid!=profile['root']['os_volume_uuid']:
            raise ValueError('Mismatched macOS root selectors')
        dt.extend(['--root-match-volume-uuid',expected_uuid])
    # The enuma DEVELOPMENT profile defaults to physical PMIC and TSENS
    # probes. Only the validated QEMU virt fixture lacks both peripherals.
    hardware_args = ' pipa-battery=0 pipa-thermal=0'
    if not a.fork_store:
        hardware_args+=' data-reset=1'
    if a.mount_check:
        assert a.seed=='02' and (payload/'kernel.macho.gpuaddon').is_file()
        hardware_args+=' apfs-boot-shim=1'
    if a.log_exec:
        hardware_args+=' exec-log=1'
    hardware_args+=' timebase-hz=62500000 use_contiguous_hint=0 arm64_maxoffset=0x7ffe000000'
    if a.counter_hz!=62500000:
        hardware_args=hardware_args.replace('62500000',str(a.counter_hz))
    if a.preemption_scale!=1:
        hardware_args+=f' ml-timeout-sched-preemption-scale={a.preemption_scale} ml-timeout-sched-preemption-b-scale={a.preemption_scale}'
    if a.interrupt_scale!=1:
        hardware_args+=f' ml-timeout-interrupt-masked-scale={a.interrupt_scale} ml-timeout-interrupt-masked-b-scale={a.interrupt_scale}'
    if a.gop:
        board=tomllib.loads((Path.home()/'lab/vm-device/board.toml').read_text())
        configured=board['os_overrides']['macos-27.3-26C5035r']['payload']['kernel_args']
        params=display_options(configured,a.gop_scale)
        if a.board_simulator:
            audit=json.loads(a.record.with_name('prelink-audit.json').read_text())
            if audit['candidate_sha256']!=record['candidate_sha256']:
                raise ValueError('Simulation profile audit mismatch')
            params.extend(simulator_options(configured,audit['fileset_entries']))
        hardware_args+=' '+' '.join(params)
    cfg = f'''version = 1
[boot]
timeout = 10
default = "enuma-link-test"
[kits]
autoload = false
[[driver]]
path = "Payloads/DarwinBoot.efi"
[[entry]]
id = "enuma-link-test"
title = "enuma 26C5035r {record['format']} - verified media"
type = "xnu"
path = "Payloads/kernel.macho"
initrd = "Payloads/scratch-data.img"
args = "-v serial=3 debug=0x14e kt_fixed_zones=120{' vc-text=1' if a.text_console else ''}{hardware_args}"
'''
    command_line=tomllib.loads(cfg)['entry'][0]['args']
    if len(command_line.encode('ascii'))>=1000:
        raise ValueError('DarwinBoot command line too long')
    assert ('data-reset=' in cfg)==(a.fork_store is None)
    (payload.parent/'unixnu.toml').write_text(cfg)
    uart = run/'uart.log'
    monitor = run/'qmp.sock'
    cmd = [str(qemu),'-L',str(arm/'share/qemu'),'-L',str(arm/'share/seabios'),'-M','virt,gic-version=3','-accel','tcg',
           '-cpu',a.cpu+f',cntfrq={a.counter_hz}','-smp',str(a.cpus),'-m',str(a.memory),'-nic','none','-display','none',
           '-monitor','none','-no-reboot','-serial',f'file:{uart}',
           '-qmp',f'unix:{monitor},server=on,wait=off',
           '-drive',f'if=pflash,format=raw,readonly=on,file={code}',
           '-drive',f'if=none,id=esp,format=raw,readonly=on,file=fat:{esp}',
           '-device','virtio-blk-pci,drive=esp','-device','ramfb','-device','qemu-xhci','-device','usb-kbd']
    cmd += media
    if a.icount:
        # Match make-dt.py's 1 GHz TCG fixture independently of host contention.
        cmd[cmd.index('-accel')+1] = 'tcg,thread=single'
        cmd += ['-icount','shift=0,align=off,sleep=on','-rtc','clock=vm']
    if a.exceptions:
        cmd += ['-d','int','-D',str(run/'exceptions.log')]
    env = dict(os.environ, LD_LIBRARY_PATH=str(arm/'lib/x86_64-linux-gnu'),
               QEMU_MODULE_DIR=str(arm/'lib/x86_64-linux-gnu/qemu'))
    subprocess.run([qemu,'--version'],env=env,check=True)
    print('Running QEMU',qemu,digest(qemu),flush=True)
    if a.virt_devices:
        hardware = virtual_devices(a,cmd,env,dt,payload/'kernel.macho.adt')
        print('Actual QEMU resources',hardware,flush=True)
    else:
        hardware = None
        subprocess.run(dt, check=True)
    vm_media.adt_for_guest(a,profile,payload/'kernel.macho.adt')
    cmd += ['-S','-qmp',f'unix:{run}/control.sock,server=on,wait=off']
    trace = None
    if a.trace_skywalk:
        if a.exceptions or a.control_native or not a.kernel_console:
            p.error('Use this diagnostic with --kernel-console and without --exceptions')
        trace = skywalk_probe(record)
        cmd += ['-d','cpu,nochain','-dfilter',f"{trace['call']:#x}+4,{trace['after']:#x}+4",'-D','/dev/stdout']
    hashes = {str(f.relative_to(esp)):digest(f) for f in esp.rglob('*') if f.is_file()}
    hashes.update({f.name:digest(f) for f in (qemu,code)})
    (run/'inputs.json').write_text(json.dumps(dict(command=cmd,device_tree=dt,hashes=hashes,config=cfg,
        timeout=a.timeout,format=record['format'],hardware=hardware,root_match=expected_uuid,
        virtual_platform=a.virtual_platform,board_simulator=a.board_simulator,
        system_volume=True,data_volume=True,mode="clone-sparse-data-store" if a.fork_store else "new-sparse-data-store"), indent=2)+'\n')
    print('START',time.asctime(time.gmtime()),'UTC',*cmd,flush=True)
    keysent = False
    begin = time.monotonic()
    with (run/'emulator.log').open('wb') as err, socket.socket(socket.AF_UNIX) as sock:
        proc = subprocess.Popen(cmd, env=env, stdout=subprocess.PIPE if trace else err, stderr=err)
        if trace:
            reader = threading.Thread(target=log_skywalk_results,args=(proc.stdout,run,trace),daemon=True)
            reader.start()
        try:
            for _ in range(150):
                if proc.poll() is not None:
                    raise RuntimeError(f'QEMU exited before QMP: {proc.returncode}')
                try:
                    sock.connect(str(monitor))
                    break
                except (FileNotFoundError,ConnectionRefusedError):
                    time.sleep(.1)
            else:
                raise TimeoutError('QMP unavailable')
            sock.settimeout(20)
            with sock.makefile('rwb',buffering=0) as stream:
                print('QMP',json.loads(stream.readline()),flush=True)
                qmp(stream,'qmp_capabilities')
                actual_cpus = qmp(stream,'query-cpus-fast')
                counters = [qmp(stream,'qom-get',path=cpu['qom-path'],property='cntfrq') for cpu in actual_cpus]
                if counters!=[a.counter_hz]*a.cpus:
                    raise RuntimeError(f'Mismatched guest counter: {counters!r}')
                print('Verified CPU counters (Hz)',counters,flush=True)
                vm_media.query_media(stream,qmp,run)
                qmp(stream,'cont')
                next_samples = [30,60,100,160,240,360,480,*range(540,1141,60),*range(1200,43201,120)]
                limit=a.timeout
                next_sample = 0
                last_log = 0
                seen = set()
                captures = []
                while proc.poll() is None and time.monotonic()-begin < limit:
                    elapsed = time.monotonic()-begin
                    if uart.is_file() and last_log!=uart.stat().st_size:
                        raw = uart.read_bytes()
                        last_log = len(raw)
                        for marker,tag in [(b'menu: shown','menu'),(b'inputs validated; exiting boot services','handoff'),
                                           (b'boot refused','refused'),(b'panic(cpu','panic')]:
                            if tag in seen or marker not in raw:
                                continue
                            seen.add(tag)
                            print(f'{elapsed:.3f}s {tag}',flush=True)
                            if tag=='handoff' and a.text_console:
                                captures = [(elapsed+delay,f'xnu-{i}.png')
                                            for i,delay in enumerate((.65,1.2,2.3,5,10))]
                            time.sleep(.35)
                            screenshot(stream,run/(tag+'.png'))
                            if tag=='menu':
                                qmp(stream,'send-key',keys=[dict(type='qcode',data='ret')])
                                print('QMP sent Return to UEFI menu',flush=True)
                                keysent=True
                    if captures and elapsed>=captures[0][0]:
                        _,name = captures.pop(0)
                        screenshot(stream,run/name)
                    if a.kernel_console and 'handoff' in seen and next_samples and elapsed>=next_samples[0]:
                        folder=run/('at-'+str(next_samples.pop(0)))
                        folder.mkdir()
                        screenshot(stream,folder/'frame.png')
                        kernel_console(stream,record,folder,a.kernel,trace)
                        info=folder/'debugger.json'
                        if info.exists() and int(json.loads(info.read_text()).get('caller','0'),16):
                            print('XNU reports a panic. Capturing final state.',flush=True)
                            break
                    if elapsed>=next_sample:
                        for request in sorted(run.glob('extend-to-*.txt')):
                            match=re.fullmatch('extend-to-([1-9][0-9]{1,4})[.]txt',request.name)
                            if not match or request.resolve()!=request or request.stat().st_size>20:
                                continue
                            proposed=int(match[1])
                            if limit<proposed<=43200 and request.read_text().strip()==a.run.name:
                                print(f'Updating measurement limit from {limit}s to {proposed}s',flush=True)
                                limit=proposed
                        print(f'{elapsed:.3f}s uart={last_log} cpus={len(qmp(stream,"query-cpus-fast"))}',flush=True)
                        regs=qmp(stream,'human-monitor-command',**{'command-line':'info registers'})
                        print('\n'.join(x for x in regs.splitlines() if re.search(r'\b(PC|PSTATE|SP)=',x)), flush=True)
                        next_sample=elapsed+5
                    time.sleep(.2)
                if proc.poll() is None:
                    screenshot(stream,run/'last.png')
                    if a.kernel_console and not a.control_native and 'handoff' in seen:
                        kernel_console(stream,record,run,a.kernel,trace)
                    print('Stopped controlled experiment after %.2fs'%(time.monotonic()-begin),flush=True)
                    qmp(stream,'quit')
                    proc.wait(timeout=15)
        finally:
            if proc.poll() is None:
                proc.terminate()
                proc.wait(timeout=20)
            print('QEMU exit',proc.returncode,'UEFI input',keysent,flush=True)
            if trace:
                reader.join(timeout=15)
                if reader.is_alive():
                    raise RuntimeError('Network test observation incomplete')
    def contents(step):
        path = run/step
        return path.read_text(errors='replace') if path.is_file() else ''
    progress = [line for line in contents('progress.log').splitlines() if line.strip()]
    messages = '\n'.join([contents('messages.log'),*[contents(f.name) for f in sorted(run.glob('console-ring-*.log'))]])
    panic = json.loads(contents('debugger.json') or '{}')
    handoff = bool(keysent and 'handoff' in seen and 'refused' not in seen)
    kernel_seen = bool(progress or 'Darwin Kernel Version' in messages)
    stages=vm_media.stage_report(contents,run)
    (run/'stages.json').write_text(json.dumps(stages,indent=2))
    if proc.returncode or not handoff:
        status, code = 'loader-or-emulator-error', 2
    elif int(panic.get('caller','0'),16) or 'panic' in seen or contents('panic.log'):
        status, code = 'kernel-panic', 3
    elif 'MACH Reboot' in messages:
        status, code = 'kernel-reboot', 3
    elif stages['vfs_mountroot mounted'] or stages['launchd']:
        status, code = 'inspect-mount-and-userspace-logs', 4
    elif kernel_seen and expected_uuid and expected_uuid in messages and 'Waiting on ' in messages:
        status, code = 'waiting-for-profile-root', 4
    elif kernel_seen:
        status, code = 'kernel-started-review-storage-log', 4
    else:
        status, code = 'loader-handoff-only', 5
    result = dict(status=status,exit=code,firmware_handoff=handoff,keyboard_to_uefi=keysent,
                  kernel_output=kernel_seen,task=progress[-1] if progress else None,
                  reboot_message='MACH Reboot' in messages,panic=panic,system_images_attached=True,
                  data_store_attached=True,desktop_verified=False,tablet_qualified=False,
                  kernel_sha256=record['candidate_sha256'],requested_os_uuid=expected_uuid)
    (run/'result.json').write_text(json.dumps(result,indent=2)+'\n')
    print('Measured boot progress',json.dumps(result),flush=True)
    raise SystemExit(code)

if __name__=='__main__':
    main()
