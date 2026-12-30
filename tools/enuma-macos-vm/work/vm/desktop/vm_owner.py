"""Package just this lab's reproducibly built macOS mount verifier for the UniXNU engineering profile."""
from pathlib import Path
import hashlib,json,os,re,runpy,struct,subprocess,sys
lab=Path.home()/'lab'
core=Path.home()/'acceptance/build/deps/UniXNU-build-2b6651380f0aa41a'
original=lab/'inputs/ipsw.trustcache'
def sha(data):return hashlib.sha256(data).hexdigest()
def directory(executable):
    """Verify the linker's ad hoc signature and all pages of our own program."""
    data=executable.read_bytes()
    magic,cpu,sub,kind,n,span=struct.unpack_from('<6I',data)
    assert (magic,cpu,sub,kind)==(0xfeedfacf,0x100000c,0x80000002,2)
    assert span+32<len(data)
    at=32
    sigs=[]
    for _ in range(n):
        cmd,size=struct.unpack_from('<II',data,at)
        assert size>=8 and size%8==0
        if cmd==0x1d:sigs.append(struct.unpack_from('<II',data,at+8))
        at+=size
    assert at==32+span
    (start,length),=sigs
    assert start>=at and start+length<=len(data)
    blob=data[start:start+length]
    marker,total,slots=struct.unpack_from('>III',blob)
    assert marker==0xfade0cc0 and total<=len(blob) and slots==1
    slot,index=struct.unpack_from('>II',blob,12)
    assert slot==0 and 20<=index<total
    marker,n,version,flags,h,ident,special,blocks,limit,unit,algo,platform,shift=struct.unpack_from('>9I4B',blob,index)
    assert marker==0xfade0c02 and index+n<=total and flags==0x20002 and special==0
    assert unit==32 and algo==2 and shift==12 and limit==start and blocks==(limit+4095)//4096
    d=blob[index:index+n]
    assert d[ident:].split(b'\0',1)[0]==b'apfs_boot_util'
    assert h+32*blocks<=len(d)
    for off in range(blocks):
        page=data[off*4096:min((off+1)*4096,limit)]
        assert hashlib.sha256(page).digest()==d[h+32*off:h+32*(off+1)]
    ipsw=subprocess.check_output([lab/'apps/ipsw/ipsw','macho','info','--sig','--no-color',executable],text=True)
    assert re.search(r'CDHash:\s+'+sha(d)+r'\s',ipsw)
    return sha(d)[:40],blocks
def modules(f):
    b=f.read_bytes()
    n=struct.unpack_from('<I',b)[0]
    assert n in (3,4)
    idx=struct.unpack_from(f'<{n}I',b,4)+(len(b),)
    assert idx[0]==4*(n+1) and all(a<z for a,z in zip(idx,idx[1:]))
    return [b[a:z] for a,z in zip(idx,idx[1:])]
def locations(label):
    assert __debug__ and lab.resolve()==Path('/home/ubuntu/lab') and re.fullmatch('mount-[0-9]+',label)
    src=lab/'probes'/label/'bootshim/apfs_boot_util'
    out=lab/'fixtures'/label
    assert src.resolve()==src and out.resolve()==out
    return src,out
def check(label):
    exe,out=locations(label)
    cd,pages=directory(exe)
    addon=out/'owner.gpuaddon'
    trust=out/'owner.trustcache'
    first=modules(original)
    allmods=modules(trust)
    assert len(first)==3 and len(allmods)==4 and first==allmods[:3]
    version,ident,entries=struct.unpack_from('<I16sI',allmods[-1])
    assert version==2 and entries==1 and allmods[-1][24:]==bytes.fromhex(cd)+bytes([2,0,0,0])
    read=runpy.run_path(str(core/'scripts/addon-add-dir.py'))['read']
    assert read(addon)==[('bootshim/apfs_boot_util',0o755,exe.read_bytes())]
    return dict(adapter=label,macho_sha256=sha(exe.read_bytes()),verified_pages=pages,apple_modules_unchanged=True,
                apple_module_count=len(first),lab_program_count=entries,addon_sha256=sha(addon.read_bytes()),
                bundle_sha256=sha(trust.read_bytes()))
def build(label,other):
    exe,out=locations(label)
    twin,_=locations(other)
    assert exe!=twin and exe.read_bytes()==twin.read_bytes()
    assert all((Path.home()/'logs'/('p3-mount-adapter-'+s.split('-')[1]+'.rc')).read_text().strip()=='0' for s in (label,other))
    code,pages=directory(exe)
    print('Reproducible ARM64e lab executable, signed pages verified',pages,sha(exe.read_bytes()))
    assert list(exe.parent.iterdir())==[exe]
    assert sha(original.read_bytes())==json.loads((lab/'inputs/ipsw.trustcache.json').read_text())['bundle_sha256']
    out.mkdir()
    tools=core/'scripts'
    empty=out/'empty.bin'
    empty.write_bytes(b'NGPUADD2'+struct.pack('<IIQ',0,0,24))
    subprocess.run([sys.executable,'-B',tools/'addon-add-dir.py',empty,out/'owner.gpuaddon','bootshim',exe.parent],check=True)
    subprocess.run([sys.executable,'-B',tools/'trust-append-module.py',original,out/'owner.trustcache',code],check=True)
    report=check(label)
    print('Verified original modules and one engineering program',json.dumps(report))
    with (out/'manifest.json').open('x') as f:json.dump(report,f,indent=2)
def attach(label,payload):
    _,out=locations(label)
    record=check(label)
    assert record==json.loads((out/'manifest.json').read_text())
    assert payload.resolve().is_relative_to(lab/'esp')
    os.link(out/'owner.gpuaddon',payload/'kernel.macho.gpuaddon')
    os.link(out/'owner.trustcache',payload/'kernel.macho.trustcache')
    return record
if __name__=='__main__':build(*sys.argv[1:])
