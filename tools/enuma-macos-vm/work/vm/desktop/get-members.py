"""Download selected product members only. Enforce exact ranges, resume verified prefixes."""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import argparse
import hashlib
import json
import os
import shutil
import sys
import time
import zlib

home = Path.home()
lab = home/'lab'
core = home/'acceptance/build/deps/UniXNU-build-2b6651380f0aa41a'
sys.path.insert(0,str(core/'scripts'))
from unixnu.ipsw import RangeFile

expected_url = 'https://updates.cdn-apple.com/2026FallSeed/53df7654-4865-4259-8dae-30177b76f104/UniversalMac_27.3_26C5035r_Restore.ipsw'
permitted = {
    'OS':'141-22233-021.dmg.aea', 'Cryptex1,SystemOS':'141-22145-021.dmg.aea',
    'Cryptex1,AppOS':'141-22106-021.dmg','KernelCache':'kernelcache.release.mac17j',
    'StaticTrustCache':'Firmware/141-22233-021.dmg.aea.trustcache',
    'Cryptex1,SystemTrustCache':'Firmware/141-22145-021.dmg.aea.trustcache',
    'Cryptex1,AppTrustCache':'Firmware/141-22106-021.dmg.trustcache',
}
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('components',nargs='+',choices=permitted)
parser.add_argument('-j',type=int,default=4,choices=range(1,9))
a=parser.parse_args()
m=json.loads((lab/'results/members.json').read_text())
if not __debug__ or (m['url'],m['build'],m['product'])!=(expected_url,'26C5035r','Mac17,11'):
    raise SystemExit('Wrong build or disabled checks')
dest=lab/'inputs/ipsw/26C5035r'
assert dest.is_dir() and dest.resolve()==dest
r=RangeFile(expected_url,retries=6)
assert r.size==m['size']==27206093542
assert len(set(a.components))==len(a.components)
print('Validated range support. HEAD size',r.size,'GET requires HTTP 206 and exact Content-Range.')
block=8*1024*1024

def readpart(offset,length):
    assert 0<length<=block
    before=time.monotonic()
    part=r._request(offset,offset+length-1)
    assert len(part)==length
    print(f'HTTP 206 bytes {offset}-{offset+length-1}/{r.size} {time.monotonic()-before:.2f}s',flush=True)
    return part

def download(key):
    d=m['items'][key]
    assert d['member']==permitted[key]
    n=d['length']
    at=d['start']
    count=d['compressed']
    assert 0<count<12*1024**3 and 0<n<12*1024**3 and 0<at<at+count<=r.size
    assert d['method'] in (0,8) and (d['method']!=8 or count<40*1024*1024)
    if not d['method']:assert count==n
    name=Path(d['member']).name
    out=dest/name
    record=dest/(name+'.json')
    prefix=dest/(name+'.ranges')
    raw=dest/(name+'.partial')
    for p in (out,record,prefix,raw):
        assert p.resolve()==p and not p.is_symlink()
    started=time.monotonic()
    def check(path):
        crc=0
        h=hashlib.sha256()
        h384=hashlib.sha384()
        assert path.stat().st_size==n
        with path.open('rb') as f:
            while chunk:=f.read(block):
                crc=zlib.crc32(chunk,crc)
                h.update(chunk)
                h384.update(chunk)
        assert crc==d['crc'],key
        return dict(component=key,member=d['member'],source='remote',size=n,sha256=h.hexdigest(),
                    sha384=h384.hexdigest(),crc32=hex(crc),content_bytes=count)
    if out.exists():
        result=check(out)
        assert json.loads(record.read_text())==result
        print('Verified existing',result)
        return
    assert not record.exists() and shutil.disk_usage(dest).free>n+8*1024**3
    print('Member',name,key,'offset',at,'payload bytes',count)
    pos=0
    if raw.exists():
        with raw.open('rb') as f:
            for line in prefix.read_text().splitlines():
                offset,length,digest=line.split()
                assert int(offset)==pos and int(length)==min(block,n-pos)
                data=f.read(int(length))
                assert hashlib.sha256(data).hexdigest()==digest
                pos+=len(data)
            assert not f.read(1)
        print('Verified contiguous prefix bytes',pos)
    if not d['method']:
        with raw.open('ab' if pos else 'xb') as f, prefix.open('a') as journal, ThreadPoolExecutor(a.j) as pool:
            pending={}
            next_pos=pos
            while pos<n:
                while next_pos<n and len(pending)<a.j:
                    length=min(block,n-next_pos)
                    pending[next_pos]=pool.submit(readpart,at+next_pos,length)
                    next_pos+=length
                part=pending.pop(pos).result()
                f.write(part)
                f.flush()
                print(pos,len(part),hashlib.sha256(part).hexdigest(),file=journal,flush=True)
                pos+=len(part)
                if pos%(128<<20)==0 or pos==n:
                    print(f'{key} {pos}/{n} ({pos/n:.2%}) elapsed {time.monotonic()-started:.1f}s',flush=True)
    else:
        assert not pos and not raw.exists()
        decompressor=zlib.decompressobj(-15)
        with raw.open('xb') as f:
            for start in range(0,count,block):
                part=readpart(at+start,min(block,count-start))
                f.write(decompressor.decompress(part,n+1-f.tell()))
                assert f.tell()<=n and not decompressor.unconsumed_tail
            f.write(decompressor.flush())
            assert decompressor.eof and not decompressor.unused_data
    result=check(raw)
    assert not out.exists()
    raw.rename(out)
    with record.open('x') as f: json.dump(result,f,indent=2)
    with (lab/'results'/(name+'.json')).open('x') as f: json.dump(result,f,indent=2)
    print('Verified ZIP member CRC, sizes and digest',result,flush=True)

for key in a.components:download(key)
