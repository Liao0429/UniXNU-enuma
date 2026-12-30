"""Build the experimental filesystem writer only for the nested, isolated data-seed machine."""
from pathlib import Path
import difflib,hashlib,io,re,subprocess,tarfile
lab=Path.home()/'lab'
tree=lab/'src/linux-apfs-rw'
out=lab/'probes/seed-v2'
pin='84d02be3d0d9cbbd38cbd1b71866dd275c1427a4'
assert __debug__ and lab==Path('/home/ubuntu/lab') and out.resolve()==out and not out.exists()
assert subprocess.check_output(['git','-C',tree,'rev-parse','HEAD'],text=True).strip()==pin
out.mkdir()
arc=subprocess.check_output(['git','-C',tree,'archive',pin])
with tarfile.open(fileobj=io.BytesIO(arc)) as archive:
    archive.extractall(out,filter='data')
def apply(name,before,after):
    assert before!=after
    text=''.join(difflib.unified_diff(before.splitlines(True),after.splitlines(True),fromfile='a/'+name,tofile='b/'+name,n=2))
    print(text,flush=True)
    f=out/name
    assert f.resolve()==f and f.stat().st_nlink==1 and f.read_text()==before
    f.write_text(after)
# Only file extents affect the cumulative user-data counters. Keep all the
# volume allocated-block accounting, including every metadata allocation.
for name,lines in [('node.c',5),('object.c',1)]:
    before=(out/name).read_text()
    after,n=re.subn(r'^\t+le64_add_cpu\(&vsb_raw->apfs_total_blocks_(?:alloced|freed), 1\);\n','',before,flags=re.M)
    assert n==lines and before.count('apfs_fs_alloc_count')==after.count('apfs_fs_alloc_count')>0
    apply(name,before,after)
# Linux symlinkat has no mode argument. In this standalone writer the single
# owning process sets its mask per entry to convey the template's mode.
before=(out/'namei.c').read_text()
assert before.count('S_IFLNK | 0x1ed')==1
after=before.replace('S_IFLNK | 0x1ed','S_IFLNK | (0777 & ~current_umask())')
apply('namei.c',before,after)
subprocess.run(['make','-j3'],cwd=out,check=True)
print('Uninstalled TCG writer only:',pin,hashlib.sha256((out/'apfs.ko').read_bytes()).hexdigest())
