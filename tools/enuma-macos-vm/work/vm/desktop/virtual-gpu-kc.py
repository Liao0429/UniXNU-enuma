"""Inspect the Apple-supplied VirtualMac GPU set. No board pins or boot artifacts changed."""
from pathlib import Path
import hashlib,json,os,plistlib,struct,subprocess,sys,zipfile
lab=Path.home()/'lab'
core=Path.home()/'acceptance/build/deps/UniXNU-build-2b6651380f0aa41a'
sys.path.insert(0,str(core/'scripts'))
from unixnu.ipsw import RangeFile, im4p_payload
from unixnu.util import lzfse
assert __debug__ and lab==lab.resolve()==Path('/home/ubuntu/lab')
m=json.loads((lab/'results/members.json').read_text())
assert m['url']=='https://updates.cdn-apple.com/2026FallSeed/53df7654-4865-4259-8dae-30177b76f104/UniversalMac_27.3_26C5035r_Restore.ipsw'
dest=lab/'inputs/ipsw/26C5035r'
assert dest.resolve()==dest
raw_file=dest/'kernelcache.vma2.decompressed'
report=lab/'results/virtual-graphics.json'
def digest(data):
    return hashlib.sha256(data).hexdigest()
def obtain():
    assert not raw_file.exists() and not report.exists()
    class Limited(RangeFile):
        total=0
        def readinto(self,buffer):
            n=super().readinto(buffer)
            self.total+=n
            if self.total>120<<20:raise ValueError('Metadata and virtual KC read cap exceeded')
            return n
    r=Limited(m['url'],retries=4)
    assert r.size==m['size']==27206093542
    with zipfile.ZipFile(r) as z:
        assert z.getinfo('BuildManifest.plist').file_size==36512180
        manifest=z.read('BuildManifest.plist')
        assert digest(manifest)=='58f18ab4195aef17c4d398bc8d9275b64f245730f637cea935343b4dfc2dff4a'
        d=plistlib.loads(manifest)
        assert d['ProductBuildVersion']==m['build']=='26C5035r' and 'VirtualMac2,1' in d['SupportedProductTypes']
        identities=[i['Manifest'] for i in d['BuildIdentities'] if i['Info']['DeviceClass']=='vma2macosap']
        assert identities
        for key in ('OS','Cryptex1,SystemOS','Cryptex1,AppOS'):
            assert all(i[key]['Info']['Path']==m['items'][key]['member'] for i in identities)
            print('Reusing existing',key,m['items'][key]['member'])
        name='kernelcache.release.vma2'
        assert all(i['KernelCache']['Info']['Path']==name for i in identities)
        info=z.getinfo(name)
        assert 1<<20<info.file_size<80<<20 and info.compress_size<80<<20
        source=z.read(name)
        sha384=hashlib.sha384(source).digest()
        assert all(i['KernelCache']['Digest']==sha384 for i in identities)
        print('Build identities',len(identities),'verified ZIP CRC and SHA-384',name,len(source),sha384.hex())
    raw=subprocess.run([lzfse(),'-decode'],input=im4p_payload(source),stdout=subprocess.PIPE,check=True).stdout
    if raw[:4]==b'\xca\xfe\xba\xbe':
        count=struct.unpack_from('>I',raw,4)[0]
        assert 1<=count<32
        slices=[struct.unpack_from('>5I',raw,8+i*20) for i in range(count)]
        [(cpu,sub,off,length,alignment)]=[s for s in slices if s[0]==0x100000c]
        assert length+off<=len(raw)
        raw=raw[off:off+length]
    assert raw[:4]==b'\xcf\xfa\xed\xfe' and 4<<20<len(raw)<220<<20
    meta=dict(build=m['build'],device='vma2macosap',member=name,source_bytes=len(source),
              sha384=sha384.hex(),crc32=info.CRC,bytes=len(raw),sha256=digest(raw),
              metadata_and_member_read=r.total)
    with raw_file.open('xb') as h:h.write(raw)
    with report.open('x') as h:json.dump(meta,h,indent=2)
if not report.exists():obtain()
meta=json.loads(report.read_text())
assert raw_file.resolve()==raw_file and raw_file.stat().st_nlink==1
buf=raw_file.read_bytes()
assert len(buf)==meta['bytes'] and digest(buf)==meta['sha256']
print('Verified virtual driver source',json.dumps(meta))
n=struct.unpack_from('<I',buf,16)[0]
at=32
files=[]
for _ in range(n):
    typ,length=struct.unpack_from('<II',buf,at)
    assert 8<=length<=len(buf)-at
    if typ==0x80000035:
        first=struct.unpack_from('<I',buf,at+24)[0]
        key=buf[at+first:at+length].split(b'\0',1)[0].decode()
        files.append(key)
    at+=length
print('Kernel fileset entries',len(files))
for name in sorted(files):
    if any(k in name for k in ('GPU','Virt','Display','IOSurface','IOMobileGraphics','IOAVFamily','AppleARMPlatform')):
        print(name)
assert any('AppleParavirtGPU' in x for x in files)
