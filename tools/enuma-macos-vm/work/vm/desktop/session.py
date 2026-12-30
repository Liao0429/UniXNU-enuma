"""Run one private QEMU test, or validate its inputs without starting a guest."""
import argparse,os,re,shutil,subprocess,sys,time
from pathlib import Path
import vm_media,vm_overlay

home=Path.home()
lab=home/'lab'
tools=lab/'tools'
core=home/'acceptance/build/deps/UniXNU-build-2b6651380f0aa41a'
arm=home/'tools/armvirt'
kernel=lab/'build/out/enuma/macos-27.3-26C5035r/enuma_macos/kernel/kernel.macho'
native=lab/'logs/r27/native'
record=native/'prelink.json'
llvm=home/'tools/llvm23/verified/usr/lib'
qemu=arm/'rr/quantum-png/qemu-system-aarch64'
baseline='36307a5cb8cc026aebdf346405b45e3adc3bd05e10180e4b7f2a9151c91520aa'

def child_environment():
    return dict(os.environ, PATH=str(llvm/'llvm-23/bin')+':'+os.environ['PATH'],
                LD_LIBRARY_PATH=str(llvm/'x86_64-linux-gnu'),PYTHONDONTWRITEBYTECODE='1',
                UNIXNU_TOOLCHAIN=str(arm/'unixnu-kernel-01'),GIT_TERMINAL_PROMPT='0')
def commands(name,seconds,resume):
    out=lab/'boot'/name
    boot=[sys.executable,'-Bu',tools/'desktop-probe.py','--arm',arm/'root','--efi',lab/'probes/gop-01',
        '--core',core,'--kernel',kernel,'--record',record,'--run',out,'--esp',lab/'esp'/name,
        '--kernel-console','--virt-devices','--profile-root','--counter-hz','24000000','--emulator',qemu,
        '--memory','6144','--window','3584','--timeout',str(seconds),'--cpus','8','--icount',
        '--preemption-scale','8','--interrupt-scale','8','--gop','--seed','02','--mount-check','mount-07',
        '--log-exec','--board-simulator','--gop-scale','1','--virtual-platform']
    if resume:boot.extend(['--fork-store',resume])
    return {
        'boot-'+name:boot,
        'ring-'+name+'-01':[sys.executable,'-Bu',tools/'qmp-logs.py',name,'r27','01'],
        'markers-'+name+'-01':[sys.executable,'-Bu',tools/'boot-events.py',name],
    }
def log_path(job,ext):return home/'logs'/('p3-'+job+ext)
def validate(name,seconds,resume):
    assert __debug__ and lab.resolve()==lab==Path('/home/ubuntu/lab') and tools.resolve()==tools
    if not (re.fullmatch(r'b[1-9][0-9]{1,5}',name) and 900<=seconds<=43200):raise ValueError('Invalid experiment or duration')
    if (lab/'boot'/name).exists() or (lab/'esp'/name).exists() or (lab/'fixtures'/('store-'+name+'.raw')).exists():
        raise ValueError('Existing run. Use a new label.')
    for job in commands(name,seconds,resume):
        if any(log_path(job,x).exists() for x in ('.log','.rc')):raise ValueError('Existing logs')
    vm_media.check_source_profile(resume,True,True)
    assert vm_media.document(record)['candidate_sha256']==vm_media.digest(kernel)==baseline
    assert vm_media.document(native/'prelink-audit.json')['candidate_sha256']==baseline
    proof=vm_media.document(record)
    assert vm_media.digest(Path(proof['native']))==proof['inputs']['native_sha256']
    assert (home/'logs/p3-r27.rc').read_text().strip()=='0'
    for item in [core/'profiles/os/macos-27.3-26C5035r/profile.toml',lab/'fixtures/mount-07/manifest.json',
                 lab/'policies/os-only.vroot',qemu,arm/'root/usr/share/AAVMF/AAVMF_CODE.fd',
                 lab/'probes/gop-01/package/Build/Out/AARCH64-DEBUG/UniXNU.efi',
                 lab/'probes/gop-01/build/DarwinBoot/DEBUG_CLANGPDB/AARCH64/DarwinBoot.efi']:
        assert item.is_file(),item.name
    original=vm_media.document(lab/'results/volumes.json')
    assert set(original)=={'OS','App','SystemOS'}
    for entry in original.values():
        source=lab/'inputs/ipsw/26C5035r'/entry['filename']
        assert source.resolve()==source and source.stat().st_size==entry['bytes'] and entry['sha256_matches'] and entry['volume_uuid_matches']
    meta=vm_media.document(lab/'fixtures/data-02/audit.json')
    assert not meta['errors'] and vm_media.digest(lab/'fixtures/data-02/base.dbr')==meta['encoded_sha256']
    if resume:
        parent=vm_overlay.source(resume,meta)
        vm_overlay.inspect(parent,meta)
    available=int(re.search(r'(?m)^MemAvailable:\s+(\d+)',Path('/proc/meminfo').read_text())[1])
    print('Inputs present, R27 native kernel and template verified. Media verified block by block on guest reads.')
    print('Available memory MiB',available//1024,'guest disk free MiB',shutil.disk_usage(lab).free>>20)
    return available
def run(name,seconds,resume):
    env=child_environment()
    out=lab/'boot'/name
    procs={}
    def start(k,cmd):
        with log_path(k,'.log').open('xb') as f:
            print('Starting',k,flush=True)
            procs[k]=subprocess.Popen(cmd,cwd=home,env=env,stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT)
    jobs=commands(name,seconds,resume)
    boot,ring,markers=jobs
    start(boot,jobs[boot])
    try:
        while procs[boot].poll() is None:
            # The kernel handoff frame is taken before XNU's message buffer
            # becomes readable. Start collection once the first checkpoint exists.
            if ring not in procs and (out/'at-30/frame.png').is_file() and (out/'control.sock').is_socket():
                start(ring,jobs[ring])
            if markers not in procs and (out/'console-ring-01.log').is_file():
                start(markers,jobs[markers])
            time.sleep(.5)
    finally:
        for job,proc in procs.items():
            rc=proc.wait()
            with log_path(job,'.rc').open('x') as f:print(rc,file=f)
            print('Finished',job,rc,flush=True)
    if len(procs)!=3 or any(proc.returncode for key,proc in procs.items() if key!=boot):
        raise RuntimeError('Incomplete exit or trace collection. Inspect logs.')
    return procs[boot].returncode
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('name',help='new label such as b101')
    p.add_argument('--seconds',type=int,default=5400)
    p.add_argument('--resume',help='previously finished experiment on this profile')
    p.add_argument('--run',action='store_true',help='actually launch this one finite measurement')
    a=p.parse_args()
    try:avail=validate(a.name,a.seconds,a.resume)
    except (ValueError,FileNotFoundError) as exc:p.error(str(exc))
    if a.run:
        if avail<7000*1024:raise SystemExit('Not enough available RAM for another 6 GiB guest')
        if shutil.disk_usage(lab).free<18<<30:raise SystemExit('Not enough space for a private 16 GiB Data store')
        sys.exit(run(a.name,a.seconds,a.resume))
    print('Check only. No VM started and no Data initialized.')
