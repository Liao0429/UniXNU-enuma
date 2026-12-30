"""Run the experimental APFS writer only in a separate TCG machine with a new scratch disk."""
from pathlib import Path
import argparse, hashlib, os, re, subprocess, uuid, stat, sys
lab=Path.home()/'lab'
amd=Path.home()/'tools/armvirt/root/usr'
src=lab/'src'
q=lab/'apps/deps/usr/bin/qemu-system-x86_64'
p=argparse.ArgumentParser(description=__doc__)
p.add_argument('job',type=Path)
p.add_argument('--gib',type=int,default=4,choices=(4,8,16,24))
p.add_argument('--template',type=Path,help='read-only newc tree of the first-install Data template')
p.add_argument('--writer',type=Path,help='static archive writer for ownership and attributes')
p.add_argument('--template-metadata',action='store_true',help='preserve symlink modes and count only data extents as user data')
a=p.parse_args()
if not __debug__ or Path.home()!=Path('/home/ubuntu'): p.error('Requires the private build VM')
out=a.job.resolve()
assert out.is_relative_to(lab/'fixtures') and not out.exists()
out.mkdir()
def digest(f):
    with f.open('rb') as h:return hashlib.file_digest(h,'sha256').hexdigest()
def run(*args,**kwargs):
    print('+',*map(str,args),flush=True)
    return subprocess.run(args,check=True,**kwargs)
disk=out/'data.raw'
with disk.open('xb') as f:f.truncate(a.gib<<30)
module=src/'linux-apfs-rw/apfs.ko'
if a.template_metadata:
    assert out.parent==lab/'fixtures' and re.fullmatch(r'data-\d+',out.name)
    assert a.writer and a.writer.resolve().parent==lab/'fixtures'/out.name.replace('data-','writer-')
    assert a.template and a.template.resolve()==lab/'fixtures/template-01.cpio'
    module=lab/'probes/seed-v2/apfs.ko'
    # Alternate private fixture for the same profile. Only one seed may be
    # attached to a test at a time, and overlays must also match its full hash.
    identity=str(uuid.UUID((lab/'fixtures/data-01/volume-id').read_text().strip())).upper()
else:
    identity=str(uuid.uuid4()).upper()
print('Writer module',module,digest(module))
(out/'volume-id').write_text(identity+'\n')
run(src/'apfsprogs/mkapfs/mkapfs','-u',identity,'-L','Data',disk)
init=r'''#!/bin/busybox sh
export PATH=/bin
/bin/busybox --install -s /bin
mount -t proc proc /proc
mount -t sysfs sys /sys
mount -t devtmpfs dev /dev
exec >/dev/console 2>&1
set -x
work() {
  insmod /crc.ko || return 11
  insmod /apfs.ko || return 12
  ls -l /dev/vd*
  mount -t apfs -o readwrite /dev/vda /new || return 13
  cd /new || return 14
  if test -b /dev/vdb; then
    if test -e /writer; then
      /writer /dev/vdb || return 15
    else
      cpio -idm </dev/vdb || return 15
    fi
    test -f private/var/db/dslocal/nodes/Default/users/root.plist || return 16
    ls -ld private private/var/db private/var/db/dslocal Library Users
  else
    mkdir -p private/test || return 16
    echo 'APFS TCG I/O test 26C5035r' > private/test/proof || return 17
    ln -s private/test/proof link || return 18
  fi
  cd /
  sync
  umount /new || return 19
  mount -t apfs -o ro,cknodes /dev/vda /new || return 20
  if test -b /dev/vdb; then
    sha256sum /new/private/var/db/dslocal/nodes/Default/users/root.plist || return 21
  else
    grep -q 'APFS TCG' /new/link || return 22
  fi
  umount /new || return 23
}
work
status=$?
set +x
echo "DATA-VM-STATUS=$status"
sync
poweroff -f
'''
initrd=out/'init.cpio'
with initrd.open('xb') as f:
    def add(name,mode,data=b'',dev=(0,0)):
        filename=name.encode()+b'\0'
        fields=(add.index,mode,0,0,1,0,len(data),0,0,*dev,len(filename),0)
        add.index+=1
        f.write(b'070701'+b''.join(b'%08X'%v for v in fields)+filename)
        f.write(bytes((-f.tell())%4))
        f.write(data)
        f.write(bytes((-f.tell())%4))
    add.index=1
    for name in ('dev','bin','proc','sys','new'):
        add(name,stat.S_IFDIR|0o755)
    add('dev/console',stat.S_IFCHR|0o600,dev=(5,1))
    add('bin/busybox',stat.S_IFREG|0o755,Path('/usr/bin/busybox').read_bytes())
    crc=Path('/usr/lib/modules')/os.uname().release/'kernel/lib/libcrc32c.ko.zst'
    add('crc.ko',stat.S_IFREG|0o644,subprocess.check_output(['zstd','-qdc',crc]))
    add('apfs.ko',stat.S_IFREG|0o644,module.read_bytes())
    add('init',stat.S_IFREG|0o755,init.encode())
    if a.writer:
        assert a.template
        add('writer',stat.S_IFREG|0o755,a.writer.read_bytes())
    add('TRAILER!!!',0)
    f.write(bytes((-f.tell())%512))
kernel=lab/'apps/vmlinuz'
assert kernel.is_file() and kernel.stat().st_size>10000000
cmd=[str(q),'-L',str(amd/'share/qemu'),'-L',str(amd/'share/seabios'),'-M','pc','-accel','tcg','-m','1300','-cpu','max','-smp','2','-display','none','-serial','stdio','-monitor','none','-no-reboot','-nic','none','-nodefaults','-kernel',str(kernel),'-append','console=ttyS0 panic=1 rdinit=/init','-initrd',str(initrd),'-drive',f'file={disk},if=virtio,format=raw,cache=writeback']
if a.template:
    path=a.template.resolve()
    assert path.is_relative_to(lab/'fixtures') and path.is_file() and path.stat().st_size%512==0
    print('Seed transport digest',digest(path))
    cmd+=['-drive',f'file={path},if=virtio,format=raw,readonly=on']
print('New standalone TCG disk, UUID',identity,'command',cmd,flush=True)
env=dict(os.environ,LD_LIBRARY_PATH=str(amd/'lib/x86_64-linux-gnu'),QEMU_MODULE_DIR=str(amd/'lib/x86_64-linux-gnu/qemu'))
serial=out/'serial.log'
with serial.open('xb') as log:
    r=subprocess.run(cmd,env=env,stdout=log,stderr=subprocess.STDOUT,timeout=1200)
lines=serial.read_text(errors='replace').splitlines()
print('Serial bytes',serial.stat().st_size,'exit',r.returncode)
print('\n'.join(lines[-24:]))
if r.returncode!=0 or 'DATA-VM-STATUS=0' not in lines:raise SystemExit('APFS writer did not pass')
run(lab/'apps/apfs-build/apfsutil',disk)
print('Verified writer and read-only remount',disk)
