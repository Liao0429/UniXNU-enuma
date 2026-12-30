"""Audit the independent APFS read-back and round trip every allocated disk page."""
import collections, hashlib, json, os, re, stat, sys
from pathlib import Path
lab=Path.home()/'lab'
core=Path.home()/'acceptance/build/deps/UniXNU-build-2b6651380f0aa41a'
sys.path[:0]=[str(core/'scripts'),str(core/'drivers/DarwinBoot/Test')]
import packed_ramdisk as pack
from unixnu.runtime import seed_uuid
which=sys.argv[1]
assert __debug__ and re.fullmatch(r'\d+',which)
src=lab/'fixtures'/('data-'+which)
mounted=lab/('data-ro-'+which)
raw=src/'data.raw'
base=src/'base.dbr'
expected=json.loads((lab/'fixtures'/sys.argv[2]).with_suffix('.entries.json').read_text())
attrs=json.loads((lab/'fixtures'/('writer-'+which)/'attributes.json').read_text())
assert os.path.ismount(mounted) and os.statvfs(mounted).f_flag & os.ST_RDONLY
folder=mounted/'root'
counts=collections.Counter()
modes=collections.Counter()
errors=[]
seen=set()
def inspect(entry):
    st=entry.stat(follow_symlinks=False)
    path=Path(entry.path)
    name=path.relative_to(folder).as_posix()
    if name not in expected or name in seen:
        errors.append((name,'unknown/duplicate'))
        return
    seen.add(name)
    mode,uid,gid,digest=expected[name]
    if (uid,gid)!=(st.st_uid,st.st_gid):errors.append((name,'owner',uid,gid,st.st_uid,st.st_gid))
    if mode!=st.st_mode:
        if stat.S_ISLNK(mode) and stat.S_ISLNK(st.st_mode):
            modes[str((oct(mode),oct(st.st_mode)))]+=1
        else:errors.append((name,'mode',oct(mode),oct(st.st_mode)))
    if stat.S_ISDIR(st.st_mode):
        data=b''
        counts['dirs']+=1
        for ch in os.scandir(path):inspect(ch)
    elif stat.S_ISREG(st.st_mode):
        data=path.read_bytes()
        counts['files']+=1
    elif stat.S_ISLNK(st.st_mode):
        data=os.fsencode(os.readlink(path))
        counts['links']+=1
    else:raise RuntimeError(name)
    if hashlib.sha256(data).hexdigest()!=digest:errors.append((name,'digest'))
    attrnames=os.listxattr(path,follow_symlinks=False)
    if name in attrs or 'com.apple.rootless' in attrnames:
        d=os.getxattr(path,'com.apple.rootless',follow_symlinks=False)
        if hashlib.sha256(d).hexdigest()!=attrs.get(name):errors.append((name,'attr'))
        counts['metadata']+=1
for entry in os.scandir(folder):inspect(entry)
for name in expected.keys()-seen:errors.append((name,'missing'))
print('Data readback',len(seen),'entries',counts,'symlink modes (Linux normalizes)',modes,'mismatches',len(errors))
for err in errors[:25]:print(err)
assert not errors and len(seen)==len(expected) and counts['metadata']==len(attrs)
if not base.exists():pack.pack(raw,base)
meta,header=pack.inspect(base)
assert header[32:36]==b'NXSB' and meta['packed'] and meta['bytes']==raw.stat().st_size
identity=seed_uuid(core,base)
assert identity==(src/'volume-id').read_text().strip()
logical,spans=pack.regions(base.read_bytes())
pages={}
for offset,span in spans:
    for i in range(0,len(span),4096):pages[offset+i]=span[i:i+4096]
checked=0
with raw.open('rb') as f:
    for start,end in pack.data_ranges(f,logical):
        f.seek(start)
        for off in range(start,end,4096):
            page=f.read(4096)
            assert page==pages.pop(off,bytes(4096)),off
            checked+=1
assert not pages
report=dict(volume_uuid=identity,entries=len(seen),counts=counts,symlink_mode_differences=modes,errors=len(errors),
            allocated_pages_checked=checked,disk_physical_bytes=raw.stat().st_blocks*512,**meta)
print(json.dumps(report,indent=2))
with (src/'audit.json').open('x') as out:json.dump(report,out,indent=2)
