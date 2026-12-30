"""Stream original QEMU PNGs, limited to local display/input commands over pinned SSH.
No network listener, disk recording, command execution, monitor passthrough or input log.
"""
import hashlib,json,os,re,struct,sys,time
from pathlib import Path
from desktop_probe_helpers import connect
KEYS=set('shift shift_r alt alt_r ctrl ctrl_r meta_l meta_r esc minus equal backspace tab bracket_left bracket_right ret semicolon apostrophe grave_accent backslash comma dot slash spc caps_lock home pgup pgdn end left up down right insert delete'.split())
KEYS.update('0123456789abcdefghijklmnopqrstuvwxyz')
KEYS.update('f'+str(n) for n in range(1,13))
BUTTONS={'left','right','middle','wheel-up','wheel-down'}

def event(value):
    if type(value)!=list or len(value)!=3:raise ValueError()
    kind,arg,x=value
    if kind=='move' and all(type(n)==int and 0<=n<=32767 for n in (arg,x)):
        return [dict(type='abs',data=dict(axis=a,value=v)) for a,v in zip('xy',(arg,x))]
    if type(x)!=bool:raise ValueError()
    if kind=='key' and arg in KEYS:
        return [dict(type='key',data=dict(key=dict(type='qcode',data=arg),down=x))]
    if kind=='btn' and arg in BUTTONS:
        return [dict(type='btn',data=dict(button=arg,down=x))]
    raise ValueError()

def select_vm(value):
    root=Path.home()/'lab/boot'
    assert __debug__ and root.resolve()==Path('/home/ubuntu/lab/boot')
    def allowed(out):
        return (out.resolve()==out and re.fullmatch('b[0-9]+',out.name) and (out/'control.sock').is_socket()
                and (out/'volumes.json').is_file() and (out/'handoff.png').is_file() and not (out/'result.json').exists())
    if value=='current':
        candidates=[d for d in root.iterdir() if allowed(d)]
        if not candidates:raise ValueError()
        return max(candidates,key=lambda d:int(d.name[1:]))
    if re.fullmatch('b[0-9]+',value) and allowed(root/value):return root/value
    raise ValueError()

def flush_keys(call,held):
    for key in tuple(reversed(held)):
        call('input-send-event',events=event([*key,False]))
        held.remove(key)

def dispatch(call,values,held):
    if type(values)!=list or len(values)>32:raise ValueError()
    if not call('query-status')['running']:return False
    for v in values:
        if v==['release']:
            flush_keys(call,held)
            continue
        events=event(v)
        if v[0]=='move':
            call('input-send-event',events=events)
            continue
        key=(v[0],v[1])
        if v[2]==(key in held):continue
        call('input-send-event',events=events)
        if v[2]:held.append(key)
        else:held.remove(key)
    return True

def totals(call):
    rows={x['device']:x['stats'] for x in call('query-blockstats') if x.get('device')}
    reads=sum(rows['media'+key]['rd_bytes'] for key in ('OS','SystemOS','App'))
    return struct.pack('>QQQ',reads,rows['store']['rd_bytes'],rows['store']['wr_bytes'])
def stream(target,version):
    out=select_vm(target)
    assert version in ('1','2')
    held=[]
    last=None
    stamp=0
    counters=b''
    with os.fdopen(os.memfd_create('EnumaConsole',os.MFD_CLOEXEC),'r+b') as f:
        path=f'/proc/{os.getpid()}/fd/{f.fileno()}'
        sink=sys.stdout.buffer
        try:
            while raw:=sys.stdin.buffer.readline(8192):
                values=json.loads(raw)
                with connect(out) as call:
                    accepted=dispatch(call,values,held)
                    if version=='2' and time.monotonic()-stamp>=1:
                        counters=totals(call)
                        stamp=time.monotonic()
                    call('screendump',filename=path,format='png')
                f.seek(0)
                frame=f.read((12<<20)+1)
                if not (len(frame)<=12<<20 and frame.startswith(b'\x89PNG\r\n\x1a\n') and frame[-8:-4]==b'IEND'):raise ValueError()
                digest=hashlib.sha256(frame).digest()
                if last==digest:frame=b''
                last=digest
                sink.write(struct.pack('>IIB',len(frame),int(out.name[1:]),int(accepted))+digest+counters+frame)
                sink.flush()
        finally:
            if held and (out/'control.sock').is_socket():
                with connect(out) as call:flush_keys(call,held)
if __name__=='__main__':
    try:stream(sys.argv[1],sys.argv[2] if len(sys.argv)>2 else '1')
    except Exception:
        sys.stderr.write('Display endpoint unavailable. Check the selected VM.\n')
        raise SystemExit(2)
