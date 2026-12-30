"""Collect the running development XNU's named console ring without stopping guest CPUs."""
from pathlib import Path
import hashlib,json,re,struct,subprocess,sys,time
from desktop_probe_helpers import connect
lab=Path.home()/'lab'
boot,build,tag=sys.argv[1:]
assert __debug__ and lab.resolve()==Path('/home/ubuntu/lab')
assert re.fullmatch('b[1-9][0-9]+',boot) and re.fullmatch('r[0-9]+',build) and re.fullmatch('[0-9]+',tag)
folder=lab/'boot'/boot
assert folder.resolve()==folder and (folder/'control.sock').is_socket()
proof=json.loads((lab/'logs'/build/'native/prelink.json').read_text())
assert proof['candidate_sha256']==json.loads((folder/'inputs.json').read_text())['hashes']['EFI/UniXNU/Payloads/kernel.macho']
native=Path(proof['native'])
with native.open('rb') as f:assert hashlib.file_digest(f,'sha256').hexdigest()==proof['inputs']['native_sha256']
layout=proof['statistics']['segment_layout']['__DATA']
old,new,size=(int(layout[x],16) for x in ('old','new','size'))
bounds={'_msgbuf':24,'_smsg_bufc':131072}
addr={}
for row in subprocess.check_output(['llvm-nm','-nm',native],text=True).splitlines():
    a=row.split()
    if len(a)<4 or a[-1] not in bounds or not a[1].startswith('(__DATA,'):continue
    symbol=a[-1]
    offset=int(a[0],16)-old
    assert 0<=offset<=size-bounds[symbol] and symbol not in addr
    addr[symbol]=offset+new
assert addr.keys()==bounds.keys()
def fetch(call,name,start,amount):
    assert name in bounds and 0<=start<=start+amount<=bounds[name]
    lo=start & ~7
    hi=(start+amount+7)&~7
    assert hi<=bounds[name]
    ret=bytearray()
    for offset in range(lo,hi,4096):
        count=min(hi-offset,4096)//8
        string=call('human-monitor-command',**{'command-line':f'x /{count}gx 0x{addr[name]+offset:x}'})
        values=re.findall(r'\b0x([0-9a-fA-F]{16})\b',string)
        if len(values)!=count:raise ValueError('Console page unavailable')
        ret+=struct.pack('<'+str(count)+'Q',*(int(s,16) for s in values))
    return bytes(ret[start-lo:start-lo+amount])
def header(call):
    tag,count,index,_,ptr=struct.unpack('<4IQ',fetch(call,'_msgbuf',0,24))
    if tag!=0x63061 or ptr!=addr['_smsg_bufc'] or not 0<=index<count<=bounds['_smsg_bufc']:
        raise ValueError('No mapped static ring on this CPU')
    return count,index
def read(call,start,length):
    return fetch(call,'_smsg_bufc',start,length) if length else b''
def sample(call,last,tail):
    size,index=header(call)
    if last is None:
        data=read(call,index,size-index).lstrip(b'\0')+read(call,0,index)
    else:
        if last==index:return index,b''
        overlap=min(len(tail),last,96)
        if overlap and read(call,last-overlap,overlap)!=tail[-overlap:]:raise BufferError('Ring discontinuity')
        if last>index:data=read(call,last,size-last)+read(call,0,index)
        else:data=read(call,last,index-last)
    if any(v<32 and v not in b'\r\n\t\x1b' for v in data):raise ValueError('Non-text record')
    return index,data
path=folder/('console-ring-'+tag+'.log')
index=None
tail=b''
failures=updates=gaps=0
start=time.monotonic()
print('Sampling',boot,'XNU static message buffer. Initial contents plus cursor changes. No key events or general memory.',flush=True)
with path.open('xb') as log:
    while (folder/'control.sock').is_socket() and not (folder/'result.json').exists() and time.monotonic()-start<43200:
        try:
            with connect(folder) as call:
                if not call('query-status')['running']:raise InterruptedError()
                cursor,block=sample(call,index,tail)
                index=cursor
            if block:
                log.write(block)
                log.flush()
                updates+=1
                tail=(tail+block)[-96:]
                print(time.strftime('%FT%TZ',time.gmtime()),'cursor',cursor,'added',len(block),'total',log.tell(),flush=True)
            failures=0
        except BufferError:
            gaps+=1
            index=None
            tail=b''
            print('WARNING: cursor gap, next update reacquires the available console',flush=True)
        except InterruptedError:pass
        except (OSError,RuntimeError,ValueError) as e:
            failures+=1
            if failures in (1,5,20):print('Console temporarily unavailable',type(e).__name__,flush=True)
            if failures>=20:raise
        time.sleep(1.5 if updates>1 else 3)
    print('Finished',updates,'updates,',gaps,'discontinuities,',log.tell(),'bytes',flush=True)
    assert updates>0 and gaps==0
