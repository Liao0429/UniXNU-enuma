"""Inspect or fork a finished, private SHNGDATA test store. Never modify a source volume."""
from pathlib import Path
import hashlib,json,os,re,socket,struct,sys,zlib
lab=Path.home()/'lab'
core=Path.home()/'acceptance/build/deps/UniXNU-build-2b6651380f0aa41a'
B=4096
def header(block,meta):
    if len(block)!=B:raise ValueError('Short header')
    magic,version,size,count,digest,generation,crc=struct.unpack_from('<8sIIQ32sII',block)
    if magic!=b'SHNGDATA' or version!=1 or size!=64 or crc!=zlib.crc32(block[:60]):
        raise ValueError('Bad store signature/version/header/CRC')
    if count*B!=meta['bytes'] or digest.hex()!=meta['sha256']:raise ValueError('Foreign seed or disk length')
    return count,(count+B*8-1)//(B*8),generation
def spans(bitmap,count):
    start=None
    for off,v in enumerate(bitmap):
        if not v and start is None:continue
        for n in range(8):
            page=off*8+n
            if v & (1<<n):
                if page>=count:raise ValueError('Beyond end of drive')
                if start is None:start=page
                if page-start>=255:
                    yield start,page+1-start
                    start=None
            elif start is not None:
                yield start,page-start
                start=None
    if start is not None:yield start,count-start

def source(name,meta):
    if not __debug__ or not re.fullmatch('b[1-9][0-9]*',name) or lab.resolve()!=Path('/home/ubuntu/lab'):raise ValueError()
    boot=lab/'boot'/name
    final=boot/'result.json'
    src=lab/'fixtures'/('store-'+name+'.raw')
    assert src.resolve()==src and src.stat().st_nlink==1 and boot.resolve()==boot
    assert final.is_file() and json.loads(final.read_text())['data_store_attached'] and (Path.home()/'logs'/('p3-boot-'+name+'.rc')).exists()
    assert src.stat().st_mtime_ns<=final.stat().st_mtime_ns
    assert all(not (boot/s).exists() for s in ('control.sock','qmp.sock'))
    info=json.loads((boot/'volumes.json').read_text())
    assert info['writable']==str(src) and info['template']==meta
    assert meta['bytes']==16<<30 and src.stat().st_size==meta['bytes']+(1<<20)==info['store_bytes']
    return src
def inspect(src,meta):
    with src.open('rb') as old:
        block=old.read(B)
        count,bb,gen=header(block,meta)
        assert (count+bb+1)*B<=src.stat().st_size
        bitmap=old.read(bb*B)
        assert len(bitmap)==bb*B
        ranges=list(spans(bitmap,count))
        total=sum(n for _,n in ranges)
        assert total==sum(v.bit_count() for v in bitmap)>0
    return (block,bitmap,bb+1,ranges,dict(generation=gen,present_pages=total,present_bytes=total*B,source_bytes_allocated=src.stat().st_blocks*512))
def validate_failures(block,meta):
    invalid=[block[:64],bytes(B),bytes([block[0]^1])+block[1:],block[:56]+bytes([block[56]^1])+block[57:]]
    for test,seed in [(data,meta) for data in invalid]+[(block,{**meta,'sha256':'00'*32}),(block,{**meta,'bytes':meta['bytes']-B})]:
        try:header(test,seed)
        except ValueError:continue
        raise RuntimeError('Negative header test failed')
    try:list(spans(b'\x80',7))
    except ValueError:pass
    else:raise RuntimeError('Out of range page accepted')
    assert list(spans(b'\x83\x07',16))==[(0,2),(7,4)]
    assert list(spans(bytes([255])*35,280))==[(0,256),(256,24)]
    print('PASS: invalid magic, short header, CRC, seed, disk size, excess bitmap and run boundaries')
def fork(name,meta,dest,base=None):
    src=source(name,meta)
    before=src.stat()
    block,bitmap,first,ranges,stats=inspect(src,meta)
    validate_failures(block,meta)
    assert dest.resolve()==dest and dest.parent==lab/'fixtures' and not dest.exists()
    restore=base is not None
    if restore:
        assert dest.name=='inspect-'+name+'.raw' and base.resolve()==base
        assert base in (lab/'fixtures/data-01/base.dbr',lab/'fixtures/data-02/base.dbr')
        assert hashlib.sha256(base.read_bytes()).hexdigest()==meta['encoded_sha256']
        sys.path.insert(0,str(core/'scripts'))
        sys.path.insert(0,str(core/'drivers/DarwinBoot/Test'))
        import packed_ramdisk
        logical,parts=packed_ramdisk.regions(base.read_bytes())
        assert logical==meta['bytes']
    else:assert re.fullmatch('store-b[0-9]+[.]raw',dest.name)
    digest=hashlib.sha256(block+bitmap)
    with src.open('rb') as old,dest.open('x+b') as new:
        new.truncate(meta['bytes'] if restore else before.st_size)
        if restore:
            for offset,data in parts:
                assert offset>=0 and offset+len(data)<=logical
                new.seek(offset)
                new.write(data)
        else:new.write(block+bitmap)
        for index,n in ranges:
            old.seek((index+first)*B)
            chunk=old.read(n*B)
            assert len(chunk)==n*B
            digest.update(chunk)
            new.seek((index+(0 if restore else first))*B)
            new.write(chunk)
        new.flush()
        os.fsync(new.fileno())
        check=hashlib.sha256(block+bitmap)
        if not restore:
            new.seek(0)
            assert new.read(first*B)==block+bitmap
        for index,n in ranges:
            new.seek((index+(0 if restore else first))*B)
            check.update(new.read(n*B))
        assert check.digest()==digest.digest()
        if restore:
            new.seek(32)
            assert new.read(4)==b'NXSB'
    assert (src.stat().st_mtime_ns,src.stat().st_size)==(before.st_mtime_ns,before.st_size)
    stats.update(origin=name,committed_digest=digest.hexdigest(),format='apfs' if restore else 'SHNGDATA',
                 destination_allocated=dest.stat().st_blocks*512)
    print('Verified present-page copy',json.dumps(stats))
    return stats
if __name__=='__main__':
    name,version=sys.argv[1:]
    assert version in ('01','02')
    seed=lab/'fixtures'/('data-'+version)
    fork(name,json.loads((seed/'audit.json').read_text()),lab/'fixtures'/('inspect-'+name+'.raw'),seed/'base.dbr')
