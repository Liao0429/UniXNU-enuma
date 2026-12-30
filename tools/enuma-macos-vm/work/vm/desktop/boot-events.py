"""Read the named log of one existing boot and save a few original milestone frames, never keyboard data."""
import re,sys,time
from pathlib import Path
from desktop_probe_helpers import connect,record_frame
lab=Path.home()/'lab'
name=sys.argv[1]
assert __debug__ and re.fullmatch(r'b[1-9][0-9]+',name) and lab.resolve()==Path('/home/ubuntu/lab')
out=lab/'boot'/name
trace=out/'console-ring-01.log'
assert out.resolve()==out and trace.is_file()
stages={
    'mount-phase':rb'exec: pid [0-9]+ apfs_boot_util',
    'after-mount':rb'exec: pid [5-9][0-9]* ',
    'bootstrap':rb'exec: pid \d+ (?:configd|logd|diskarbitrationd)',
    'windowserver':rb'exec: pid \d+ WindowServer',
    'login':rb'exec: pid \d+ loginwindow',
    'setup':rb'exec: pid \d+ Setup Assistant',
    'finder':rb'exec: pid \d+ Finder',
    'dock':rb'exec: pid \d+ Dock',
    'reboot':rb'MACH Reboot|panic\(cpu',
}
have=set()
started=time.monotonic()
offset=0
window=b''
while (out/'control.sock').exists() and not (out/'result.json').exists() and time.monotonic()-started<43200:
    with trace.open('rb') as f:
        f.seek(offset);chunk=f.read();offset=f.tell()
    if chunk:
        window=window[-300:]+chunk
        for tag,pattern in stages.items():
            if tag in have or not re.search(pattern,window):continue
            print(time.strftime('%FT%TZ',time.gmtime()),'event',name,tag,'console offset',offset,flush=True)
            try:
                with connect(out) as call:record_frame(out,call,tag)
                have.add(tag)
            except (OSError,RuntimeError,ValueError) as exc:print('Sample unavailable:',type(exc).__name__,flush=True)
        if 'reboot' in have:break
    time.sleep(1)
print('Observed',name,'markers:',sorted(have),'Desktop not inferred from process names.')
