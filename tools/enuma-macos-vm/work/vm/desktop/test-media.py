"""Test metadata, device generation, and actual drive flags without booting a CPU."""
import argparse,json,os,runpy,socket,subprocess,sys,time,tomllib
from pathlib import Path
from types import SimpleNamespace
from vm_media import attach_volumes,adt_for_guest,document,query_media,lab,seed
api=runpy.run_path(str(lab/'tools/desktop-probe.py'))
home=Path.home()
arm=home/'tools/armvirt/root/usr'
core=home/'acceptance/build/deps/UniXNU-build-2b6651380f0aa41a'
q=home/'tools/armvirt/rr/quantum-png/qemu-system-aarch64'
name=sys.argv[1]
assert name.startswith('b') and name[1:].isdigit()
a=SimpleNamespace(run=lab/'boot'/name,esp=lab/'esp'/name,core=core,profile_root=True,cpus=8,counter_hz=62500000)
a.run.mkdir()
a.esp.mkdir(parents=True)
profile=tomllib.loads((core/'profiles/os/macos-27.3-26C5035r/profile.toml').read_text())
media=attach_volumes(a,profile,document(seed/'audit.json'),document(lab/'inputs/ipsw.trustcache.json'))
sockpath=a.run/'qmp.sock'
cmd=[str(q),'-L',str(arm/'share/qemu'),'-L',str(arm/'share/seabios'),'-M','virt,gic-version=3','-accel','tcg,thread=single',
     '-cpu','cortex-a710,cntfrq=62500000','-smp','8','-m','4096','-display','none','-nic','none','-monitor','none','-serial','null',
     '-qmp',f'unix:{sockpath},server=on,wait=off','-device','ramfb','-device','qemu-xhci','-device','usb-kbd',*media]
env=dict(os.environ,LD_LIBRARY_PATH=str(arm/'lib/x86_64-linux-gnu'),QEMU_MODULE_DIR=str(arm/'lib/x86_64-linux-gnu/qemu'))
dest=a.esp/'test.adt'
dt=['python3','-B',str(a.core/'scripts/qemu-entry/make-dt.py'),'--armvirt','--armcpu','--qemu-accel','tcg',
    '--qemu-vmm-present','--nvram-proxy','--osenvironment','main','--crypto-hash-method','sha2-384',
    '--dram-size',str(4096<<20),'--smp','8','--owned-memory-size',str(2048<<20),'--output',str(dest),
    '--root-match-volume-uuid',profile['root']['os_volume_uuid']]
print(api['virtual_devices'](a,cmd,env,dt,dest))
adt_for_guest(a,profile,dest)
cmd+=['-S','-qmp',f'unix:{a.run}/control.sock,server=on,wait=off']
proc=subprocess.Popen(cmd,env=env)
try:
    for _ in range(80):
        if sockpath.exists() or proc.poll()!=None:break
        time.sleep(.1)
    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(8)
        sock.connect(str(sockpath))
        with sock.makefile('rwb',buffering=0) as s:
            print(json.loads(s.readline()))
            qmp=api['qmp']
            qmp(s,'qmp_capabilities')
            assert not qmp(s,'query-status')['running']
            query_media(s,qmp,a.run)
            print('PASS: prelaunch checks, neither boot nor disk writes requested')
            qmp(s,'quit')
    proc.wait(timeout=10)
finally:
    if proc.poll() is None:proc.terminate();proc.wait(timeout=8)
