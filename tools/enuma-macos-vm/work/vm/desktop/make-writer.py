"""Preserve the original metadata and compile the tiny, private TCG template installer."""
import hashlib,json,os,stat,subprocess,sys
from pathlib import Path
lab=Path.home()/'lab'
template=lab/'os-ro/root/System/Library/Templates/Data'
base=lab/'fixtures'/sys.argv[1]
assert __debug__ and base.resolve().parent==lab/'fixtures' and base.suffix=='.cpio'
info=json.loads(base.with_suffix('.json').read_text())
assert hashlib.sha256(base.read_bytes()).hexdigest()==info['sha256']
entries=json.loads(base.with_suffix('.entries.json').read_text())
dest=lab/'fixtures'/sys.argv[2]
assert dest.resolve().parent==lab/'fixtures'
dest.mkdir()
attrs={}
with (dest/'template-attrs.inc').open('x') as out:
    for name,(mode,uid,gid,digest) in entries.items():
        p=template/name
        if stat.S_ISLNK(mode) and not p.is_symlink():continue
        keys=set(os.listxattr(p,follow_symlinks=False))
        if 'com.apple.decmpfs' in keys:
            assert stat.S_ISREG(mode)
            keys.difference_update({'com.apple.decmpfs','com.apple.ResourceFork'})
        if stat.S_ISLNK(mode):keys.discard('com.apple.fs.symlink')
        if 'com.apple.rootless' in keys:
            data=os.getxattr(p,'com.apple.rootless',follow_symlinks=False)
            keys.remove('com.apple.rootless')
            attrs[name]=hashlib.sha256(data).hexdigest()
            text=''.join('\\x%02x'%v for v in data)
            print('{%s,(const unsigned char *)"%s",%d},'%(json.dumps(name),text,len(data)),file=out)
        assert not keys,(name,keys)
assert len(attrs)==info['attributes']['com.apple.rootless']
(dest/'attributes.json').write_text(json.dumps(attrs))
print('Original metadata entries',len(attrs))
subprocess.run(['cc','-std=c11','-static','-O2','-Wall','-Wextra','-Werror','-I',dest,lab/'tools/template-writer.c','-o',dest/'writer'],check=True)
