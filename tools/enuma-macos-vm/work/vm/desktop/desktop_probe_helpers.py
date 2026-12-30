"""Internal QMP connection to a lab guest via an existing Unix-domain socket."""
from contextlib import contextmanager
from pathlib import Path
import hashlib,json,re,socket,time
@contextmanager
def connect(out):
    assert __debug__ and (out.resolve().parent==Path('/home/ubuntu/lab/boot')) and re.fullmatch('b[0-9]+',out.name)
    with socket.socket(socket.AF_UNIX) as c:
        c.settimeout(12)
        c.connect(str(out/'control.sock'))
        with c.makefile('rwb',buffering=0) as s:
            assert 'QMP' in json.loads(s.readline())
            def call(op,**kw):
                c.sendall((json.dumps({'execute':op,'arguments':kw})+'\n').encode())
                while True:
                    data=json.loads(s.readline())
                    if 'return' in data:return data['return']
                    if 'error' in data:raise RuntimeError(data['error'])
            call('qmp_capabilities')
            yield call
def record_frame(out,call,tag):
    assert re.fullmatch(r'[a-z0-9-]+',tag)
    path=out/f'interaction-{tag}-{time.time_ns()}.png'
    assert not path.exists()
    call('screendump',filename=str(path),format='png')
    print('Captured',path.name,hashlib.sha256(path.read_bytes()).hexdigest(),flush=True)
    return path
