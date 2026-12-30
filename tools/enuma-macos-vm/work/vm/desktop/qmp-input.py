"""Local VM diagnostic: only a harmless Shift tap and absolute pointer moves."""
from pathlib import Path
import json,re,socket,sys,time
from desktop_probe_helpers import connect, record_frame
lab=Path.home()/'lab'
name=sys.argv[1]
assert __debug__ and re.fullmatch(r'b[0-9]+',name) and lab.resolve()==lab
out=lab/'boot'/name
assert out.resolve()==out and not (out/'result.json').exists()
with connect(out) as call:
    assert call('query-status')['running']
    devices=call('query-mice')
    print('Pointer devices',devices)
    assert any(x['absolute'] and x['current'] for x in devices)
    record_frame(out,call,'input-before')
    for x,y in [(15600,12500),(16400,13600)]:
        call('input-send-event', events=[dict(type='abs',data=dict(axis=a,value=v)) for a,v in [('x',x),('y',y)]])
        time.sleep(.30)
    call('send-key',keys=[dict(type='qcode',data='shift')],**{'hold-time':80})
    print('QMP accepted two pointer positions and a Shift tap')
    time.sleep(1)
    record_frame(out,call,'input-after')
