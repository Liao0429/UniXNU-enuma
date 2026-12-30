"""Stage scoped, manifest-verified Mesa CPU rendering libraries without changing installed packages."""
from pathlib import Path
import hashlib,io,os,re,subprocess,sys,tarfile
lab=Path.home()/'lab'
apps=lab/'apps/pvg-ubuntu'
assert __debug__ and lab.resolve()==lab==Path('/home/ubuntu/lab') and apps.resolve()==apps
wanted=set('mesa-vulkan-drivers libllvm20 libvulkan1 libvulkan-dev vulkan-tools libwayland-client0 libx11-xcb1 libxcb-dri3-0 libxcb-present0 libxcb-randr0 libxcb-shm0 libxcb-sync1 libxcb-xfixes0 libxshmfence1'.split())
extra={'libva2','libva-drm2','libxcb-xkb1','libxcb-keysyms1','libxrandr2','libxext6','libxrender1','libxkbcommon0','libwayland-cursor0','libwayland-egl1'}
if sys.argv[1:]:
    assert set(sys.argv[1:])<=extra
    wanted=set(sys.argv[1:])
apps.mkdir(exist_ok=True)
lists=Path('/var/lib/apt/lists')
pick={}
for pocket in ('noble-updates','noble-security','noble'):
    if set(pick)==wanted:break
    prefix='mirrors.aliyun.com_ubuntu_dists_'+pocket
    release=lists/(prefix+'_InRelease')
    subprocess.run(['gpgv','--keyring','/usr/share/keyrings/ubuntu-archive-keyring.gpg',release],check=True)
    hashes={name:(int(n),digest) for digest,n,name in re.findall(r'(?m)^\s*([a-f0-9]{64})\s+(\d+)\s+(\S+)$',release.read_text())}
    for area in ('main','universe'):
        if area=='universe' and pocket!='noble' and wanted-set(pick)=={'vulkan-tools'}:continue
        idx=lists/(prefix+'_'+area+'_binary-amd64_Packages')
        published=hashes[area+'/binary-amd64/Packages']
        raw=idx.read_bytes()
        assert (len(raw),hashlib.sha256(raw).hexdigest())==published
        print('Verified Packages',pocket,area,published[1])
        for item in raw.split(b'\n\n'):
            k=item.split(b'\n',1)[0].removeprefix(b'Package: ').decode()
            if k not in wanted or k in pick:continue
            entry=dict(a.split(': ',1) for a in item.decode().splitlines() if ': ' in a and not a.startswith(' '))
            assert entry['Package']==k and entry['Architecture']=='amd64' and entry['Filename'].startswith('pool/')
            pick[k]=entry
        if set(pick)==wanted:break
assert wanted==set(pick),wanted-set(pick)
for name,row in sorted(pick.items()):
    print('Staging',name,row['Version'],row['Size'])
    assert 0<int(row['Size'])<=80<<20
    for base in ['https://mirrors.aliyun.com/ubuntu/','https://archive.ubuntu.com/ubuntu/','https://mirrors.tuna.tsinghua.edu.cn/ubuntu/']:
        r=subprocess.run(['curl','-q','-fsSL','--proto','=https','--max-time','60','--max-filesize',row['Size'],base+row['Filename']],stdout=subprocess.PIPE)
        if r.returncode==0 and hashlib.sha256(r.stdout).hexdigest()==row['SHA256'] and len(r.stdout)==int(row['Size']):break
    else:raise ValueError('Cannot retrieve the exact package '+name)
    print('Archive SHA-256 verified',row['SHA256'])
    tarbytes=subprocess.run(['dpkg-deb','--fsys-tarfile','-'],input=r.stdout,check=True,stdout=subprocess.PIPE).stdout
    count=0
    with tarfile.open(fileobj=io.BytesIO(tarbytes),mode='r:') as bundle:
        for item in bundle:
            n=item.name.removeprefix('./')
            if item.isdir() or not n.startswith(('usr/lib/x86_64-linux-gnu/','usr/bin/vulkaninfo','usr/include/vulkan/','usr/include/vk_video/','usr/share/vulkan/icd.d/lvp')):continue
            if name=='mesa-vulkan-drivers' and 'lvp' not in n:continue
            path=apps/n
            assert path.resolve().is_relative_to(apps) and (item.isfile() or item.issym())
            if item.issym():assert (path.parent/item.linkname).resolve().is_relative_to(apps)
            if path.is_symlink():assert item.issym() and path.readlink()==Path(item.linkname)
            elif path.exists():assert item.isfile() and path.read_bytes()==bundle.extractfile(item).read()
            else:bundle.extract(item,apps,filter='data')
            count+=1
    assert count>0,name
    print('Local files',count)
print('Verified local rendering dependencies',len(pick))
