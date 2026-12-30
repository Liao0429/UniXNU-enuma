"""VM-side independent audit. The exported JSON is metadata only."""
import hashlib
import json
import struct
import sys
from collections import Counter
from pathlib import Path

home=Path.home()
base=home/'phase2'
cache=home/'acceptance/build/out/ipsw/26C5035r/kernelcache.decompressed'

def sha(p):
    with p.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()

def commands(data, start, expected_type):
    magic,arch,sub,kind,n,span,flags,_ = struct.unpack_from('<8I',data,start)
    assert (magic,arch,kind)==(0xfeedfacf,0x100000c,expected_type)
    assert sub&0xffffff==2
    off=start+32
    end=off+span
    assert end<=len(data)
    result=[]
    for _ in range(n):
        op,size=struct.unpack_from('<II',data,off)
        assert 8<=size<=end-off and not size%8
        result.append((op,off,size))
        off+=size
    assert off==end
    return sub,flags,result

def imports(data, cmds):
    [off]=[p for op,p,n in cmds if op==0x80000034 and n==16]
    loc,size=struct.unpack_from('<II',data,off+8)
    assert loc+size<=len(data) and size>=28
    version,_,_,_,imports,_,_=struct.unpack_from('<7I',data,loc)
    assert version==0
    return imports

def fileset(path, want_kernel=False):
    data=path.read_bytes()
    rootabi,_,cmds=commands(data,0,12)
    entries={}
    for op,pos,size in cmds:
        if op!=0x80000035:continue
        addr,offset,relative,_=struct.unpack_from('<2Q2I',data,pos+8)
        assert 32<=relative<size and offset+32<=len(data)
        n=data[pos+relative:pos+size].split(b'\0')[0].decode('ascii')
        assert n and n not in entries and data[offset:offset+4]==b'\xcf\xfa\xed\xfe'
        entries[n]=(addr,offset)
    assert len(set(entries.values()))==len(entries)
    _,off=entries['com.apple.kernel']
    sub,flags,child=commands(data,off,2)
    if want_kernel:
        assert flags&0x80000000
        start=lambda table:[struct.unpack_from('<Q',data,p+272)[0] for op,p,n in table if op==5 and n==288]
        assert len(start(child))==1 and start(child)==start(cmds)
        assert imports(data,cmds)==0
    return set(entries),hex(rootabi),hex(sub)

def inspect_native(path, providers):
    data=path.read_bytes()
    sub,flags,cmds=commands(data,0,2)
    [syms]=[struct.unpack_from('<4I',data,pos+8) for op,pos,n in cmds if op==2]
    symoff,count,stroff,strlen=syms
    assert count and symoff+16*count<=len(data) and stroff+strlen<=len(data)
    undef=weak=0
    covered=set()
    targets={s.encode() for s in providers}
    for n in range(count):
        i,t,sect,desc,val=struct.unpack_from('<IBBHQ',data,symoff+16*n)
        if t&0xe0: continue
        assert i<strlen
        if (t&0xe)==0:
            undef+=1
        elif desc&0x80:
            weak+=1
        else:
            s=data[stroff+i:data.index(b'\0',stroff+i,stroff+strlen)]
            if s in targets:
                covered.add(s)
    chained=imports(data,cmds)
    assert chained==undef==0 and targets==covered and len(covered)==35
    return dict(native_subtype=hex(sub),symbols=count,undefined=undef,chained_imports=chained,
                strong_providers=len(covered),other_weak_entries=weak)

def objcounts(tree):
    groups={}
    outliers=[]
    for f in (tree/'build').rglob('*.o'):
        if not f.is_file() or f.is_symlink():continue
        with f.open('rb') as src: data=src.read(16)
        if len(data)!=16:continue
        m,c,s,k=struct.unpack('<4I',data)
        if (m,c,k)!=(0xfeedfacf,0x100000c,1):continue
        p=f.relative_to(tree/'build')
        top='/'.join(p.parts[:2] if p.parts[0]=='xnu' else p.parts[:1])
        groups.setdefault(top,Counter())[hex(s)]+=1
        if s!=0xc0000002 and len(outliers)<25:outliers.append(p.as_posix())
    return groups,outliers

def audit(run):
    p=base/run
    read=lambda x:json.loads((p/x).read_text())
    d=read('kernel.json' if run in ['r14','r15'] else 'native/prelink.json')
    version=read('native/kernel.json')
    native=Path(version['native'])
    path=base/'tmp-kernels'/run/'kernel.macho' if run in ['r14','r15'] else Path(d['output'])
    link=read('native/link.json')
    prov=read('native/providers.json')
    raw=read('kernel.map.json')
    assert link['nm_undefined_count']==link['undefined_count']==0 and link['state']=='linked'
    assert read('native/chained-imports.json')['imports_count']==0
    assert not prov['missing'] and len(prov['strong'])==35
    assert sha(path)==d['candidate_sha256'] and path.stat().st_size==d['candidate_bytes']
    assert d['inputs']['kernelcache_sha256']==cachehash and d['inputs']['native_sha256']==version['native_sha256']
    assert d['inputs']==raw['inputs'] and not raw['conflicts']
    assert d['mapping_complete'] and not d['allow_missing'] and d['candidate_written']
    assert d['missing']=={} and d['stubbed']=={} and d['page_size']==4096
    entries,rootabi,sub=fileset(path,True)
    closure=set(d['closure'])
    roots=read('native/status.json')['board']['kernel']['prelink']['roots']
    positive={n for n in roots if not n.startswith('!')}
    negative={n[1:] for n in roots if n.startswith('!')}
    assert positive<=closure and not closure&negative
    assert entries==(donor&closure)|{'com.apple.kernel'}
    archives=list((p/'native').glob('archive-*.log'))+list((p/'native').glob('component-*.log'))
    assert len(archives)==13
    val=dict(run=run,cache_sha256=cachehash,prelink_sha256=sha(path),candidate_bytes=path.stat().st_size,
             native_sha256=version['native_sha256'],archive_stages=len(archives),driver_providers=len(prov['strong']),
             positive_roots=len(positive),negative_roots=len(negative),fileset_entries=len(entries),
             metadata_only=sorted(closure-donor),closure=len(closure),unpaired_donor=len(raw['missing']),
             conflicts=len(raw['conflicts']),unresolved_references=0,stubbed_functions=0,
             runtime_qualified=d['runtime_qualified'],loadable=d['loadable'],page_size=d['page_size'],
             collection_imports=0,root_cpu_subtype=rootabi,member_cpu_subtype=sub,
             native_abi_matches_collection=rootabi==sub,collection_entry_matches_kernel=True,
             native_still_available_for_byte_audit=sha(native)==version['native_sha256'])
    if val['native_still_available_for_byte_audit']:
        check=inspect_native(native,prov['strong'])
        assert sub==check['native_subtype']
        val['nlist']=check
        tree=next(q for q in native.parents if q.name=='tree')
        groups,outliers=objcounts(tree)
        val['arm64e_object_counts']=groups
        val['object_outlier_sample']=outliers
    else:
        assert run=='r14'
    path_out=p/'audit.json'
    with path_out.open('x') as f:json.dump(val,f,indent=2);f.write('\n')
    print(run, json.dumps({k:v for k,v in val.items() if not k.startswith('arm64e_') and k!='object_outlier_sample'}),flush=True)

if not __debug__:raise RuntimeError('Python assertions required')
cachehash=sha(cache)
assert cachehash=='d1003b5143ffd88439b4d45b6017f587171cfe6855660bed05370a2ea5db9fe9'
donor,donor_abi,donor_kernel_abi=fileset(cache)
assert donor_abi==donor_kernel_abi=='0xc0000002'
for name in sys.argv[1:]:audit(name)
