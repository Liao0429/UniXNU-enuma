"""Local-only QEMU media and boot tree for enuma 26C5035r."""
from pathlib import Path
import hashlib,json,os,re,runpy,struct,subprocess
lab=Path.home()/'lab'
seed=lab/'fixtures/data-01'
def digest(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def document(p):return json.loads(p.read_text())
def check_source_profile(name,virtual_platform,board_simulator):
    """A new overlay must keep its existing virtual platform and backend."""
    if not name:return
    if not re.fullmatch('b[1-9][0-9]*',name):raise ValueError('Invalid store origin')
    note=lab/'boot'/name/'inputs.json'
    if note.resolve()!=note:raise ValueError('Non-local source metadata')
    info=document(note)
    if bool(info.get('virtual_platform'))!=virtual_platform or bool(info.get('board_simulator'))!=board_simulator:
        raise ValueError('Source and requested virtual platforms differ')
    if virtual_platform and not private_platform_tokens([name]):
        raise ValueError('Source machine seed unavailable')
    if board_simulator and not virtual_platform:
        raise ValueError('Resume requires a stable virtual machine')
def mount_inputs(a,profile,payload):
    assert __debug__ and lab==Path('/home/ubuntu/lab') and lab.resolve()==lab
    assert a.profile_root and a.virt_devices and a.cpu=='cortex-a710' and not a.control_native
    assert a.run.resolve().parent==lab/'boot' and re.fullmatch('b[0-9]+',a.run.name)
    assert a.esp.resolve()==lab/'esp'/a.run.name and a.kernel.resolve().is_relative_to(lab/'build/out')
    assert a.record.resolve().is_relative_to(lab/'logs') and a.record.name=='prelink.json'
    providers=document(a.record.parent/'providers.json')
    assert providers['missing']==[]
    for sym,obj in (('_native_ufs_store_open','DataStore.o'),('_native_verified_block_root_authorized','NativeVirtioBlock.late.o'),
                    ('_native_ram_block_volume_seed','NativeRamBlock.late.o'),('_vm_media_OS','VmReadOnlyPolicies.o')):
        assert providers['strong'].get(sym)==obj
    assert document(a.record.parent/'prelink-audit.json')['candidate_sha256']==digest(payload/'kernel.macho')
    seed=lab/'fixtures'/('data-'+a.seed)
    assert seed.resolve()==seed and a.seed in ('01','02')
    meta=document(seed/'audit.json')
    assert meta['entries']==9722 and meta['counts']['metadata']==25
    if a.seed=='02':
        assert meta['symlink_mode_differences']=={}
        assert meta['volume_uuid']==document(lab/'fixtures/data-01/audit.json')['volume_uuid']
    assert not meta['errors'] and meta['bytes']==16<<30 and meta['encoded_sha256']==digest(seed/'base.dbr')
    assert meta['volume_uuid'] in (a.kernel.parent.parent/'.config').read_text()
    print('Data template',a.seed,meta['sha256'],meta['volume_uuid'],flush=True)
    trust=lab/'inputs/ipsw.trustcache'
    report=document(trust.with_suffix('.trustcache.json'))
    assert not report['modified'] and report['entries']==[18568,144,87] and digest(trust)==report['bundle_sha256']
    if a.mount_check:
        import vm_owner
        report['engineering']=vm_owner.attach(a.mount_check,payload)
        print('Volume checks for this VM',json.dumps(report['engineering']),flush=True)
    else:
        os.link(trust,payload/'kernel.macho.trustcache')
    policy=lab/'policies/os-only.vroot'
    assert policy.stat().st_size==48+(lab/'policies/OS/manifest.bin').stat().st_size
    os.link(policy,payload/'kernel.macho.vroot')
    os.link(seed/'base.dbr',payload/'scratch-data.img')
    return attach_volumes(a,profile,meta,report)
def attach_volumes(a,profile,meta,report):
    assert a.run.resolve().parent==lab/'boot' and re.fullmatch('b[0-9]+',a.run.name)
    volumes=document(lab/'results/volumes.json')
    drives=['-global','virtio-mmio.force-legacy=false']
    for k,field in (('OS','os_volume_uuid'),('SystemOS','systemos_volume_uuid'),('App','app_volume_uuid')):
        v=volumes[k]
        assert v['uuid']==profile['root'][field] and v['sha256_matches'] and v['volume_uuid_matches']
        verified=document(lab/'policies'/k/'verification.json')
        assert verified['real_c_signature_and_block_verification'] and verified['image_sha256']==v['sha256']
        image=lab/'inputs/ipsw/26C5035r'/v['filename']
        assert image.resolve()==image and image.stat().st_size==v['bytes'] and image.stat().st_mtime_ns<(lab/'results/volumes.json').stat().st_mtime_ns
        drives+=['-drive',f'file={image},if=none,id=media{k},format=raw,readonly=on',
                 '-device',f'virtio-blk-device,drive=media{k},serial=ro-{k}']
    # New destination only. A resumed test must also prove the exact template and copy all committed pages.
    store=lab/'fixtures'/('store-'+a.run.name+'.raw')
    assert store.resolve().parent==lab/'fixtures' and not store.exists()
    fork=getattr(a,'fork_store',None)
    history=None
    if fork is None:
        with store.open('xb') as h:h.truncate(meta['bytes']+(1<<20))
        assert store.stat().st_blocks==0
    else:
        import vm_overlay
        history=vm_overlay.fork(fork,meta,store)
        assert history['format']=='SHNGDATA' and history['present_pages']>0
    assert store.stat().st_nlink==1
    drives+=['-drive',f'file={store},if=none,id=store,format=raw,cache=writeback',
             '-device','virtio-blk-device,drive=store,serial=owner-data',
             '-device','virtio-keyboard-device','-device','virtio-tablet-device']
    (a.run/'volumes.json').write_text(json.dumps(dict(verified_readonly=volumes,template=meta,
        writable=str(store),store_bytes=store.stat().st_size,first_install=fork is None,history=history,trustcache=report),indent=2))
    return drives
def virtual_identity(chosen,origin=None):
    """Local QEMU guest seed, unrelated to any physical device. Never log its values."""
    widths={'unique-chip-id':8,'chip-id':4}
    def props(node,k):return [v for name,v in node[1] if name==k]
    if any(props(chosen,k) for k in widths):
        raise ValueError('Refusing to replace a platform identity')
    items={}
    for k,width in widths.items():
        values=props(origin,k) if origin is not None else [os.urandom(width)]
        if len(values)!=1 or len(values[0])!=width or values[0] in (bytes(width),b'\xff'*width):
            raise ValueError('Invalid virtual platform seed')
        items[k]=values[0]
    chosen[1].extend(items.items())

def private_platform_tokens(sessions):
    """Prevent textual identifier leaks into the evidence bundle. No identifier is returned to the host."""
    tokens=set()
    for name in sessions:
        assert __debug__ and re.fullmatch(r'b[1-9][0-9]+',name)
        note=lab/'boot'/name/'inputs.json'
        if not note.is_file() or not document(note).get('virtual_platform'):continue
        file=lab/'esp'/name/'EFI/UniXNU/Payloads/kernel.macho.adt'
        assert file.resolve()==file and note.resolve()==note
        if digest(file)!=document(note)['hashes']['EFI/UniXNU/Payloads/kernel.macho.adt']:
            raise ValueError('Private ADT mismatch')
        script=lab/'src/UniXNU-qemu/scripts/make-qemu-adt.py'
        assert subprocess.check_output(['git','-C',script.parents[1],'show','HEAD:scripts/make-qemu-adt.py'])==script.read_bytes()
        api=runpy.run_path(str(script))
        chosen=api['child'](api['parse'](file.read_bytes())[0],'chosen')
        for prop,width in (('unique-chip-id',8),('chip-id',4)):
            values=[v for k,v in chosen[1] if k==prop]
            if len(values)!=1 or len(values[0])!=width:raise ValueError('Invalid virtual fields')
            raw=values[0]
            tokens.update(v.hex().encode() for v in (raw,raw[::-1]))
            number=int.from_bytes(raw,'little')
            tokens.add(('%x'%number).encode())
            tokens.add(str(number).encode())
    return tokens

def screen_text(data,tokens):
    if tokens:
        lower=data.lower()
        if any(t in lower for t in tokens):raise ValueError('Virtual platform identifier in log, export stopped')

def adt_for_guest(a,profile,path):
    q=lab/'src/UniXNU-qemu'
    generator=q/'scripts/make-qemu-adt.py'
    assert subprocess.check_output(['git','-C',q,'show','HEAD:scripts/make-qemu-adt.py'])==generator.read_bytes()
    functions=runpy.run_path(str(generator))
    child,put,parse,serialize=(functions[k] for k in ('child','put','parse','serialize'))
    root,size=parse(path.read_bytes())
    assert size==path.stat().st_size
    chosen=child(root,'chosen')
    mm=child(chosen,'memory-map')
    defaults=child(root,'defaults')
    put(mm,'PackedRAMDisk',bytes(16))
    put(mm,'TrustCache',bytes(16))
    if getattr(a,'mount_check',None):put(mm,'GpuAddon',bytes(16))
    put(mm,'RootPolicies',bytes(16))
    props=profile['adt']['chosen']
    for key in ('boot-uuid','apfs-preboot-uuid','cryptex1-certificate-format'):
        put(chosen,key,props['string'][key].encode()+b'\0')
    put(chosen,'amfi-only-platform-code',struct.pack('<I',1))
    put(defaults,'sleep-disabled',struct.pack('<I',1))
    put(defaults,'kern.maxvnodes',struct.pack('<I',66560))
    put(child(root,'product'),'partition-style',b'macOS\0')
    platform=getattr(a,'virtual_platform',False)
    if platform:
        if (a.esp.resolve()!=lab/'esp'/a.run.name or path.resolve()!=a.esp/'EFI/UniXNU/Payloads/kernel.macho.adt'
                or not a.virt_devices or not a.profile_root or a.control_native or not a.icount):
            raise ValueError('Expected local QEMU test firmware')
        source=None
        if a.fork_store:
            if not re.fullmatch(r'b[1-9][0-9]*',a.fork_store):raise ValueError('Invalid source')
            previous=lab/'esp'/a.fork_store/'EFI/UniXNU/Payloads/kernel.macho.adt'
            note=lab/'boot'/a.fork_store/'inputs.json'
            if (previous.resolve()!=previous or note.resolve()!=note or not document(note).get('virtual_platform')
                    or document(note)['hashes']['EFI/UniXNU/Payloads/kernel.macho.adt']!=digest(previous)):
                raise ValueError('Only a verified test VM can supply an existing seed')
            source=child(parse(previous.read_bytes())[0],'chosen')
        virtual_identity(chosen,source)
    out=serialize(root)
    check,end=parse(out)
    assert serialize(check)==out and end==len(out) and b'ufshc' not in out
    for k,width in (('unique-chip-id',8),('chip-id',4)):
        assert [len(v) for n,v in child(check,'chosen')[1] if n==k]==([width] if platform else [])
    path.write_bytes(out)
    if platform:print('Local QEMU platform fields validated, values omitted.',flush=True)
    print('Apple-format DT',len(out),'bytes, packed Data and original Apple trustcache. Clock',a.counter_hz,flush=True)
def query_media(stream,qmp,run):
    info=qmp(stream,'query-block')
    (run/'qemu-block.json').write_text(json.dumps(info,indent=2))
    modes={r['device']:r['inserted']['ro'] for r in info if r.get('inserted')}
    print('QEMU block read-only states',modes,flush=True)
    assert all(modes['media'+v] for v in ('OS','SystemOS','App')) and not modes['store']
def stage_report(logs,run):
    parts=['progress.log','messages.log','panic.log',*[f.name for f in sorted(run.glob('console-ring-*.log'))]]
    text='\n'.join(logs(file) for file in parts)
    indicators=['EnumaVM:','NativeRamBlock:','PipaSourceStorage:','apfs_mount','vfs_mountroot mounted','launchd','WindowServer','loginwindow','Setup Assistant','Finder.app','panic(cpu']
    return {k:[row[:320] for row in text.splitlines() if k in row][-20:] for k in indicators}
