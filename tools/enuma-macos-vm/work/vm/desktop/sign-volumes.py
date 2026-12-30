"""Use the pinned UniXNU VerifiedRoot kit for read-only local media, with a private VM-only owner."""
from pathlib import Path
import hashlib,json,os,subprocess,sys,uuid

home=Path.home()
lab=home/'lab'
core=home/'acceptance/build/deps/UniXNU-build-2b6651380f0aa41a'
kit=core/'kits/VerifiedRoot'
cache=lab/'inputs/ipsw/26C5035r'
ver=lab/'results/volumes.json'
private=lab/'private'
policy=lab/'policies'
assert __debug__ and home==Path('/home/ubuntu') and lab.resolve()==lab
volumes=json.loads(ver.read_text())
assert set(volumes)=={'OS','SystemOS','App'}
assert len({r['bytes'] for r in volumes.values()})==3
policy.mkdir(exist_ok=True)
private.mkdir(mode=0o700,exist_ok=True)
assert private.resolve()==private and not private.stat().st_mode&0o077
key=private/'local.pem'
public=private/'local-public.pem'
if not key.exists():
    with open(key,'xb',opener=lambda p,fl:os.open(p,fl,0o600)) as f:
        subprocess.run(['openssl','genpkey','-algorithm','RSA','-pkeyopt','rsa_keygen_bits:3072'],check=True,stdout=f,stderr=subprocess.DEVNULL)
assert key.is_file() and key.resolve()==key and not key.stat().st_mode&0o077
pub=subprocess.check_output(['openssl','pkey','-in',key,'-pubout'])
if not public.exists():
    with public.open('xb') as h:h.write(pub)
assert public.read_bytes()==pub
provider=policy/'check.so'
if not provider.exists():
    subprocess.run(['cc','-std=c11','-Wall','-Wextra','-Werror','-shared','-fPIC','-O2',
        '-I',kit/'include',kit/'src/verified_root.c',kit/'tests/openssl_provider.c',
        '-lcrypto','-o',provider],check=True)
shared=set()
for name in ('App','SystemOS','OS'):
    v=volumes[name]
    image=cache/v['filename']
    dest=policy/name
    assert v['sha256_matches'] and v['volume_uuid_matches']
    assert image.resolve()==image and image.stat().st_size==v['bytes']
    if not dest.exists():
        print('Signing verified VM media',name,v['bytes'],flush=True)
        subprocess.run([sys.executable,'-B',kit/'tools/manifest.py','--image',image,'--private-key',key,
          '--public-key',public,'--volume-uuid',str(uuid.UUID(v['uuid'])),'--generation','1','--output',dest],
          check=True,stdout=subprocess.DEVNULL)
    anchor=dest/'trusted-key.bin'
    shared.add(hashlib.sha256(anchor.read_bytes()).hexdigest())
    result=dest/'verification.json'
    subprocess.run([sys.executable,'-B',kit/'tools/verify_image.py','--library',provider,
        '--manifest',dest/'manifest.bin','--trusted-key',anchor,'--image',image,'--volume-uuid',v['uuid'],
        '--minimum-generation','1','--output',result],check=True)
    r=json.loads(result.read_text())
    assert r['image_bytes']==v['bytes'] and r['volume_uuid']==v['uuid'] and r['image_sha256']==v['sha256']
    assert r['blocks_verified']*4096==v['bytes'] and (dest/'manifest.bin').stat().st_size==544+32*r['blocks_verified']
    print('Verified',name,'blocks',r['blocks_verified'],'digest',r['image_sha256'],flush=True)
assert len(shared)==1
print('PASS: one local public trust anchor. Original media verified without modification.')
