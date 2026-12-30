"""Read-only evidence audit. Python 3.11+, no extra modules, nothing extracted."""
import collections,hashlib,json,re,struct,sys,zipfile
from pathlib import Path,PurePosixPath
if not __debug__:raise SystemExit("Keep assertions enabled (remove -O)")
root=Path(__file__).resolve().parent
def sha(path):
    with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def doc(z,name):return json.loads(z.read(name))
def text(z,name):return z.read(name).decode('utf-8',errors='replace') if name in z.namelist() else ''
def check_zip(path):
    report=json.loads(path.with_suffix('.json').read_text(encoding='utf-8'))
    assert report['verified'] and report['filename']==path.name
    assert path.stat().st_size==report['bytes'] and sha(path)==report['sha256'],path
    with zipfile.ZipFile(path) as z:
        names=z.namelist()
        assert len(names)==len(set(names))==report['files']
        lines=z.read('SHA256SUMS').decode().splitlines()
        assert len(lines)==len(names)-1
        expected={}
        for line in lines:
            digest,relative=line.split('  ',1)
            p=PurePosixPath(relative)
            assert not p.is_absolute() and '..' not in p.parts and all(c not in relative for c in ('\\',':','\0'))
            assert p.suffix in ('.log','.txt','.rc','.png','.json','.ranges')
            assert re.fullmatch('[a-f0-9]{64}',digest) and relative not in expected
            expected[relative]=digest
        assert set(names)==set(expected)|{'SHA256SUMS'}
        count=0
        for name,digest in expected.items():
            with z.open(name) as f:assert hashlib.file_digest(f,'sha256').hexdigest()==digest,name
            if name.endswith('.png'):
                frame=z.read(name)
                assert frame[:8]==b'\x89PNG\r\n\x1a\n' and frame[-8:-4]==b'IEND'
                count+=1
        assert count==report['screenshots']
        print('OK',path.name,'files',len(names),'QEMU PNGs',count,'SHA256',report['sha256'])
        return count,len(names)
def check_build(z,rev):
    p='lab/logs/'+rev+'/native/'
    rc=int(z.read('logs/p3-'+rev+'.rc'))
    d=doc(z,p+'link.json')
    assert d['state']=='linked' and d['undefined_count']==d['nm_undefined_count']==0 and d['undefined_symbols']==[]
    assert not z.read(p+'undefined.txt').strip()
    providers=doc(z,p+'providers.json')
    assert providers['missing']==[] and providers['strong']
    c=doc(z,p+'chained-imports.json')
    assert c['has_chained_fixups'] and c['imports_count']==0
    result=dict(link_undefined=0,nm_undefined=0,strong_definitions=len(providers['strong']),native_imports=0,rc=rc)
    if rc:
        assert p+'prelink-audit.json' not in z.namelist()
        result.update(prelink=False)
    else:
        m=doc(z,p+'prelink-audit.json')
        pre=doc(z,p+'prelink.json')
        assert pre['format']=='MH_FILESET' and pre['candidate_written'] and pre['mapping_complete'] and not pre['allow_missing']
        assert pre['candidate_sha256']==m['candidate_sha256']
        assert m['collection_chained_imports']==m['unresolved_references']==m['stubbed_functions']==0
        assert m['closure_count']==91 and len(m['fileset_entries'])==83
        assert doc(z,p+'loader.json')['loader_parser_passed']
        result.update(prelink=True,fileset_entries=len(m['fileset_entries']),closure=m['closure_count'],sha256=m['candidate_sha256'])
    return result
def check_boot(z,boot,kernels):
    folder='lab/boot/'+boot+'/'
    result=doc(z,folder+'result.json')
    source=doc(z,folder+'inputs.json')
    assert result['exit']==int(z.read('logs/p3-boot-'+boot+'.rc'))
    assert result['kernel_sha256']==source['hashes']['EFI/UniXNU/Payloads/kernel.macho']
    assert result['kernel_sha256'] in kernels
    vol=doc(z,folder+'volumes.json')
    disks={d['device']:d['inserted']['ro'] for d in doc(z,folder+'qemu-block.json') if d.get('inserted')}
    assert disks['store'] is False and disks['esp'] is True
    assert all(disks['media'+media] for media in ['OS','SystemOS','App'])
    assert not vol['trustcache']['modified']
    assert vol['template']['errors']==0 and vol['template']['entries']==9722
    if 'engineering' in vol['trustcache']:
        owner=vol['trustcache']['engineering']
        assert owner['apple_modules_unchanged'] and owner['apple_module_count']==3 and owner['verified_pages']>0
    assert ('data-reset=1' in source['config'])==vol['first_install']
    name_list=z.namelist()
    messages='\n'.join(text(z,s) for s in name_list if s.startswith(folder) and
                       (s.endswith('/messages.log') or '/console-ring-' in s or s.endswith('/progress.log')))
    c=collections.Counter()
    for row in messages.splitlines():
        for tag in ('fs_alloc_count mismatch','exec process signature accepted','mount-complete volume Data',
                    'mount-phase-1] exited due to SIGABRT','MACH Reboot'):
            if tag in row:c[tag]+=1
    # Count only observed events, never infer a usable desktop from a process or a screenshot.
    execs=sorted(set(re.findall(r'exec: pid \d+ ([^ \r\n]+)',messages)))
    rings=sorted(s for s in name_list if s.startswith(folder+'console-ring-') and s.endswith('.log'))
    # Repeated checkpoint snapshots contain overlapping records. Use only the continuous
    # log for the per-PID and display-open checks. Never count a missed reading as zero.
    ring='\n'.join(text(z,s) for s in rings)
    summary=dict(build=kernels[result['kernel_sha256']],exit=result['exit'],status=result['status'],
                 qemu_screens=sum(s.startswith(folder) and s.endswith('.png') for s in name_list),
                 mounted_data=bool(c['mount-complete volume Data']),allocation_warning=bool(c['fs_alloc_count mismatch']),
                 launchd_accepted='launchd: exec process signature accepted' in messages,
                 mount_1_aborted=bool(c['mount-phase-1] exited due to SIGABRT']),resumed_from=(vol.get('history') or {}).get('origin'),
                 exec_names=len(execs),desktop_guaranteed=False)
    if ring:
        cursor_checks=[]
        for filename in rings:
            version=re.search(r'console-ring-([0-9]+)[.]log$',filename)[1]
            journal='logs/p3-ring-'+boot+'-'+version
            capture=text(z,journal+'.log')
            final=re.search(r'Finished (\d+) updates, (\d+) discontinuities, (\d+) bytes',capture)
            changes=[tuple(map(int,m)) for m in re.findall(r'cursor \d+ added (\d+) total (\d+)',capture)]
            length=0
            for added,subtotal in changes:
                length+=added
                assert length==subtotal
            complete=bool(final and int(final[1])==len(changes) and int(final[2])==0 and
                          length==int(final[3])==z.getinfo(filename).file_size and
                          text(z,journal+'.rc').strip()=='0')
            cursor_checks.append(dict(collector=version,updates=len(changes),continuous=complete))
        summary.update(cursors=cursor_checks,sep_wait_timeouts=ring.count('timed out waiting for AppleSEPManager'))
        scheduled=[]
        for field in sorted(k for k in name_list if k.startswith(folder+'scheduler-') and k.endswith('.json')):
            sample=doc(z,field)
            assert sample['boot']==boot and sample['kernel_sha256']==result['kernel_sha256']
            scheduled.append(sorted(set(p['name'] for p in sample['observed'].values()
                            if any(t.get('bsd_last')=='gethostuuid' and t['state']&1 for t in p['workers']))))
        if scheduled:summary.update(scheduler_samples=len(scheduled),last_hostuuid_wait=scheduled[-1])
        mounts={int(pid):int(value,0) for pid,value in re.findall(
            r'exit: pid (\d+) apfs_boot_util status (0x[0-9a-f]+|[0-9]+)',ring)}
        opened={int(pid) for pid in re.findall(
            r'NativeLegacyDisplay: client #\d+ pid=(\d+) -> status=0x0 class=IOMobileFramebufferUserClient',ring)}
        ws_pids={int(pid) for pid in re.findall(r'exec: pid (\d+) WindowServer\b',ring)}
        summary.update(ring_bytes=sum(z.getinfo(s).file_size for s in rings),mount_exit_status=mounts,
                       windowserver_pids=sorted(ws_pids),display_open_by_ws=sorted(ws_pids & opened),
                       exec_ui=sorted(set(re.findall(
                           r'exec: pid \d+ (WindowServer|loginwindow|Setup Assistant|Dock|Finder)\b',ring))))
    errors=['native_virtio_read_failures','native_virtio_integrity_failures',
            'native_data_store_failures','native_data_persist_errors']
    maxima={}
    for f in name_list:
        if not (f.startswith(folder+'telemetry-') and f.endswith('.json')):continue
        state=doc(z,f)
        for k,v in state['media'].items():
            if k.startswith('media'):assert v['wr_bytes']==0
        metrics=state['counters']
        if 'gIOPlatformUUIDAndSerialDone' in metrics:
            flag=metrics['gIOPlatformUUIDAndSerialDone']
            assert flag in (0,1)
            summary['platform_uuid_created']=bool(flag or summary.get('platform_uuid_created'))
        if not vol['first_install'] and metrics.get('native_data_persist_state')==2 and 'native_data_persist_header' in metrics:
            assert metrics['native_data_persist_header']==0
            summary['resume_observed']=True
        if 'enuma_vm_hid_reports' in metrics:
            summary['hid_reports']=max(summary.get('hid_reports',0),metrics['enuma_vm_hid_reports'])
        for field in errors+['native_legacy_transfer_calls','native_legacy_retired_frames','native_legacy_client_calls']:
            if field in metrics:maxima[field]=max(maxima.get(field,0),metrics[field])
    if all(k in maxima for k in errors):summary['block_errors']=sum(maxima[k] for k in errors)
    elif maxima:summary['missing_error_counters']=[k for k in errors if k not in maxima]
    if rings:summary['display_max']={k.removeprefix('native_legacy_'):v for k,v in maxima.items() if k.startswith('native_legacy_')}
    return summary
def main():
    files=sorted(root.glob('enuma-*.zip'))
    logs=[p for p in files if p.with_suffix('.json').exists() and 'screenshots' in json.loads(p.with_suffix('.json').read_text(encoding='utf-8'))]
    assert logs
    build={};boots={};shots=0;entries=0
    for path in logs:
        s,n=check_zip(path)
        shots+=s;entries+=n
        with zipfile.ZipFile(path) as z:
            for file in z.namelist():
                if mat:=re.fullmatch('lab/logs/(r[0-9]+)/native/link.json',file):
                    rev=mat[1];build[rev]=check_build(z,rev)
                if mat:=re.fullmatch('lab/boot/(b[1-9][0-9]+)/result.json',file):
                    assert mat[1] not in boots
                    boots[mat[1]]=path
                if file=='lab/results/volumes.json':
                    volumes=doc(z,file)
                    assert set(volumes)=={'OS','SystemOS','App'}
                    for value in volumes.values():assert value['volume_uuid_matches'] and value['sha256_matches']
                    print('APFS verified image bytes',sum(v['bytes'] for v in volumes.values()))
    kernels={v['sha256']:k for k,v in build.items() if v['prelink']}
    for k,d in sorted(build.items()):print(k,json.dumps(d,sort_keys=True))
    for k,path in sorted(boots.items(),key=lambda p:int(p[0][1:])):
        with zipfile.ZipFile(path) as z:print(k,json.dumps(check_boot(z,k,kernels),sort_keys=True))
    print('PASS: byte-level evidence verification only.',len(logs),'archives,',entries,'records,',shots,'original screenshot files.')
if __name__=='__main__':main()
