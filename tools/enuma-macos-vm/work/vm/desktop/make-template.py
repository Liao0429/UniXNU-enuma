"""Build an ownership-preserving newc stream from the verified mounted template."""
from pathlib import Path
import ast, collections, hashlib, json, os, stat, sys
lab=Path.home()/'lab'
core=Path.home()/'acceptance/build/deps/UniXNU-build-2b6651380f0aa41a'
assert __debug__ and lab==Path('/home/ubuntu/lab') and lab.resolve()==lab
assert json.loads((lab/'results/volumes.json').read_text())['OS']['sha256_matches']
script=core/'scripts/make-macos-data-seed.py'
values={node.targets[0].id:ast.literal_eval(node.value) for node in ast.parse(script.read_text()).body
        if isinstance(node,ast.Assign) and isinstance(node.targets[0],ast.Name) and node.targets[0].id in ('TEMPLATE','KEEP','READONLY')}
root=lab/'os-ro/root'
source=root/values['TEMPLATE']
assert (root/'sbin/launchd').is_file() and (root/'usr/share/firmlinks').is_file() and os.path.ismount(lab/'os-ro')
dest=(lab/'fixtures'/sys.argv[1]).resolve()
assert dest.parent==lab/'fixtures' and dest.suffix=='.cpio'
items={}
counts=collections.Counter()
attrs=collections.Counter()
owners=collections.Counter()
hardlinks={}
def add(stream,name,mode,uid,gid,timestamp,data):
    filename=os.fsencode(name)+b'\0'
    fields=(len(items)+1,mode,uid,gid,1,int(timestamp),len(data),0,0,0,0,len(filename),0)
    assert all(0<=n<=0xffffffff for n in fields) and len(filename)<4096
    stream.write(b'070701'+b''.join(b'%08X'%v for v in fields)+filename)
    stream.write(bytes((-stream.tell())%4))
    stream.write(data)
    stream.write(bytes((-stream.tell())%4))
def visit(stream,folder):
    for entry in sorted(os.scandir(folder),key=lambda e:e.name):
        path=Path(entry.path)
        name=path.relative_to(source).as_posix()
        assert all(part not in ('..','','.') for part in Path(name).parts) and not name.startswith('/')
        st=entry.stat(follow_symlinks=False)
        mode=st.st_mode
        uid,gid=st.st_uid,st.st_gid
        owners[str((uid,gid))]+=1
        link=(stat.S_ISDIR(mode) and name in values['READONLY']) or (stat.S_ISREG(mode) and not name.startswith(values['KEEP']))
        if link:
            counts['linked_dirs' if stat.S_ISDIR(mode) else 'linked_files']+=1
            data=os.fsencode('/'+values['TEMPLATE']+'/'+name)
            mode=stat.S_IFLNK|0o777
        else:
            keys=os.listxattr(path,follow_symlinks=False)
            if keys:attrs.update(keys)
            if stat.S_ISLNK(mode):
                counts['original_links']+=1
                data=os.fsencode(os.readlink(path))
            elif stat.S_ISREG(mode):
                counts['kept']+=1
                data=path.read_bytes()
                assert len(data)==st.st_size
                counts['kept_bytes']+=len(data)
                if st.st_nlink>1:hardlinks.setdefault(st.st_ino,[]).append(name)
            elif stat.S_ISDIR(mode):
                data=b''
                counts['dirs']+=1
            else:raise RuntimeError((name,mode))
        assert name not in items
        add(stream,name,mode,uid,gid,st.st_mtime,data)
        items[name]=[mode,uid,gid,hashlib.sha256(data).hexdigest()]
        if stat.S_ISDIR(mode):visit(stream,path)
with dest.open('xb') as f:
    visit(f,source)
    add(f,'TRAILER!!!',0,0,0,0,b'')
    f.write(bytes((-f.tell())%512))
report={'counts':counts,'attributes':attrs,'owners':owners,'hardlink_groups':len(hardlinks),
        'rules':values,'entries':len(items),'stream_size':dest.stat().st_size,'sha256':hashlib.sha256(dest.read_bytes()).hexdigest()}
print(json.dumps(report,indent=2))
assert 'private/var/db/dslocal/nodes/Default/users/root.plist' in items and 'private/var/db/.AppleSetupDone' not in items
with dest.with_suffix('.entries.json').open('x') as f:json.dump(items,f)
with dest.with_suffix('.json').open('x') as f:json.dump(report,f,indent=2)
