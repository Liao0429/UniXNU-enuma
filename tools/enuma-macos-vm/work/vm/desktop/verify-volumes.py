"""Check all three local Apple APFS images and, if explicitly selected, drop two source containers."""
import argparse, hashlib, json, os, subprocess, sys
from pathlib import Path

p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--remove-confirmed-archives',action='store_true')
a=p.parse_args()
home=Path.home()
lab=home/'lab'
cache=lab/'inputs/ipsw/26C5035r'
if not __debug__ or str(home)!='/home/ubuntu' or cache.resolve()!=cache:
    p.error('Private Linux VM required')
members=json.loads((lab/'results/members.json').read_text())
board=json.loads((home/'phase2/r23/native/status.json').read_text())['board']
assert members['build']==board['ipsw']['build']=='26C5035r'
assert members['product']==board['ipsw']['product']=='Mac17,11'
checks={}
def regular(f):
    assert f.resolve()==f and f.is_file() and f.parent==cache and f.stat().st_nlink==1, f
def sha(f,alg='sha256'):
    with f.open('rb') as stream:
        return hashlib.file_digest(stream,alg).hexdigest()
approved=('141-22233-021.dmg.aea','141-22145-021.dmg.aea')
frozen=[]
for item in board['userdata']['windows']:
    component=item['component']
    name=item['name']
    entry=members['items'][component]
    image=cache/entry['member'].removesuffix('.aea')
    regular(image)
    with image.open('rb') as f:
        assert os.pread(f.fileno(),4,32)==b'NXSB'
    digest=sha(image)
    expected=board['root'][name.lower()+'_image_sha256']
    print(name,image.name,image.stat().st_size,'sha256',digest,'expected',expected,flush=True)
    assert digest==expected
    info=subprocess.check_output([lab/'apps/apfs-build/apfsutil',image],text=True)
    print(info,flush=True)
    uuid=board['root'][name.lower()+'_volume_uuid']
    assert info.splitlines()[0]=='Volume 0 '+uuid
    checks[name]=dict(filename=image.name,uuid=uuid,bytes=image.stat().st_size,sha256=digest,sha256_matches=True,volume_uuid_matches=True)
    if entry['member'] in approved:
        archive=cache/entry['member']
        receipt=json.loads((lab/'results'/(archive.name+'.json')).read_text())
        assert receipt['member']==archive.name
        if a.remove_confirmed_archives:
            regular(archive)
            before=archive.stat()
            assert before.st_size==receipt['size']==entry['length'] and sha(archive)==receipt['sha256']
            frozen.append((archive,before))
    else:
        assert name=='App' and sha(image,'sha384')==entry['manifest_digest']
assert set(checks)=={'OS','SystemOS','App'}
print('All three raw volumes match pins and UUIDs.')
summary=lab/'results/volumes.json'
if summary.exists():
    assert json.loads(summary.read_text())==checks
else:
    with summary.open('x') as h:
        json.dump(checks,h,indent=2)
if a.remove_confirmed_archives:
    assert {path.name for path,_ in frozen}==set(approved) and len(frozen)==2
    assert os.uname().nodename=='enuma-build'
    assert int(subprocess.check_output(['lsblk','-bndo','SIZE','/dev/vda']))==192*1024**3
    for path,st in frozen:
        regular(path)
        assert path.stat()==st
    for path,st in frozen:
        print('Confirmed removal of redundant container',path.name,st.st_size,flush=True)
        path.unlink()
    assert all(not path.exists() for path,st in frozen)
    for v in checks.values():
        regular(cache/v['filename'])
        assert (cache/v['filename']).stat().st_size==v['bytes']
    print('Both named source containers absent, verified APFS images retained. Removed bytes',sum(st.st_size for path,st in frozen))
