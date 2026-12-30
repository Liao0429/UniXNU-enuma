"""Bounded chunk reader for blank-VM macOS tracev3. No private string recovery.

Format / independent test fixtures:
https://github.com/Sootmark/unifiedlog/tree/94edc049177f433de621d509c54d3e0131ce17a9
Supports both the 16 KiB 0x0c streams and the 32 KiB 0x09 RLE test fixtures.
"""
import ctypes as c
import struct

MAX_BLOCK=4<<20
def checked(ok):
    if not ok:raise ValueError('malformed or unsupported log block')
def u24(data,p):
    checked(p+3<=len(data))
    return int.from_bytes(data[p:p+3],'little')
def tokens(tape,rle,groups):
    offset=0
    def take():
        nonlocal offset
        checked(offset//2<len(tape))
        v=(tape[offset//2]>>((offset&1)*4))&15
        offset+=1
        return v
    while groups:
        t=take()
        repeat=1
        if rle:
            checked(t!=15)
            if groups>1:
                if take()==15:
                    repeat=4
                    while True:
                        add=take()
                        repeat+=add
                        if add!=15:break
                else:offset-=1
        for _ in range(min(groups,repeat)):
            yield t
            groups-=1
def zbm(data):
    checked(data[:4] in (b'ZBM\x0c',b'ZBM\x09'))
    rle=data[3]==9
    pos=4
    out=bytearray()
    while True:
        n,size=u24(data,pos),u24(data,pos+3)
        checked(6<=n<=len(data)-pos and size<=(32768 if rle else 16384) and len(out)+size<=MAX_BLOCK)
        a=data[pos:pos+n]
        pos+=n
        if not size:
            checked(n==6 and not any(data[pos:]))
            return bytes(out)
        if n==size+6:
            out.extend(a[6:])
            continue
        lit=15
        di,bi,ti=[u24(a,p) for p in (6,9,12)]
        checked(lit<=di<=bi<=ti<=n-17)
        lim=(di,bi,ti)
        bank=int.from_bytes(a[-17:],'little')
        table=[((bank>>(i*10))&255,(bank>>(i*10+8))&3) for i in range(13)]
        end=len(out)+size
        dist=8
        for t in tokens(a[ti:n-17],rle,(size+7)//8):
            if t<3:
                checked(bi<lim[2])
                bits,inc=a[bi],t
                bi+=1
            else:
                bits,inc=table[t-3]
            if inc:
                checked(inc<=2 and di+inc<=lim[1])
                dist=int.from_bytes(a[di:di+inc],'little')
                di+=inc
            for i in range(min(8,end-len(out))):
                if bits&(1<<i):
                    checked(lit<lim[0])
                    out.append(a[lit])
                    lit+=1
                else:
                    checked(0<dist<=len(out))
                    out.append(out[-dist])
        checked(len(out)==end)
def chunkset(data):
    if data[:3]==b'ZBM':return zbm(data)
    checked(data[:4] in (b'bv41',b'bv4-'))
    size=int.from_bytes(data[4:8],'little')
    checked(0<size<=MAX_BLOCK)
    if data[:4]==b'bv4-':
        checked(len(data)>=8+size)
        return data[8:8+size]
    n=int.from_bytes(data[8:12],'little')
    checked(0<n<=len(data)-12 and n<=MAX_BLOCK)
    func=c.CDLL('liblz4.so.1').LZ4_decompress_safe
    func.argtypes=(c.c_void_p,c.c_void_p,c.c_int,c.c_int)
    func.restype=c.c_int
    out=c.create_string_buffer(size)
    checked(func(data[12:12+n],out,n,size)==size)
    return out.raw
def records(blob):
    p=0
    while p+16<=len(blob):
        kind,sub,length=struct.unpack_from('<IIQ',blob,p)
        checked(length<=len(blob)-p-16 and length<=MAX_BLOCK)
        yield kind,sub,blob[p+16:p+16+length]
        p+=16+((length+7)&~7)
    checked(len(blob)-8<p<=len(blob)+7 and not any(blob[p:]))
def catalog_pids(data):
    # The process key in each 0x6001 header is local to its preceding 0x600b catalog.
    checked(len(data)>=24)
    strings,offset,count=struct.unpack_from('<HHH',data)
    checked(strings<=offset and offset+24<=len(data))
    pos=24+offset
    pids={}
    for _ in range(count):
        checked(pos+40<=len(data))
        first,second,pid=struct.unpack_from('<QII',data,pos+8)
        images=struct.unpack_from('<I',data,pos+32)[0]
        pos+=40+16*images
        checked(pos+8<=len(data))
        subs=struct.unpack_from('<I',data,pos)[0]
        pos+=8+((subs*6+7)&~7)
        checked(pos<=len(data))
        checked((first,second) not in pids or pids[first,second]==pid)
        pids[first,second]=pid
    return pids
def check():
    import gzip,hashlib
    from pathlib import Path
    root=Path.home()/'lab/src/unifiedlog/tests/fixtures/mandiant/big_sur'
    sets={}
    for d in ('lzbitmap','Special','Signpost'):
        raw=gzip.decompress(next((root/d).glob('*.tracev3.gz')).read_bytes())
        blocks=[b for a,_,b in records(raw) if a==0x600d]
        print('Fixture',d,len(blocks),blocks[0][:4],flush=True)
        joined=b''.join(chunkset(b) for b in blocks)
        print('Expanded',len(joined),hashlib.sha256(joined).hexdigest())
        sets[d]=joined
    assert sets['lzbitmap'] and sets['lzbitmap'] in (sets['Special'],sets['Signpost'])
    for bad in (b'',b'ZBM\x0c',b'ZBM\x0c\x03\x00\x00\x00\x00\x00',b'ZBM\x0c\x06\x00\x00\x0a\x00\x00'):
        try:zbm(bad)
        except ValueError:continue
        raise AssertionError('invalid stream accepted')
    # Independent 0c example with a literal bitmap, previous-distance copies, then table slot 15.
    header=lambda a,b:a.to_bytes(3,'little')+b.to_bytes(3,'little')
    content=header(23,23)+(24).to_bytes(3,'little')+b'enuma_vm'+b'\xff'+b'\xf0'+bytes(17)
    wire=b'ZBM\x0c'+header(6+len(content),16)+content+header(6,0)
    assert zbm(wire)==b'enuma_vmenuma_vm'
    print('PASS 0c stream, matched independently compressed public log, rejected malformed streams')
if __name__=='__main__':check()
