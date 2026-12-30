"""Require strong transport counters in the late display archive (VM-only)."""
import difflib
from pathlib import Path
lab=Path.home()/'lab'
vm=lab/'vm-device'
path=vm/'scripts/enuma_macos.py'
assert __debug__ and lab==Path('/home/ubuntu/lab') and path.resolve()==path and path.stat().st_nlink==1
assert 'enuma_input::start(this,inputLoop)' in (vm/'package/PipaMacHidInput.cpp').read_text()
before=path.read_text()
where="        'NativeVirtioBlock.late.o':"
item="""        'PipaMacHidInput.late.o': 'native_virtio_input_devices native_virtio_input_events native_virtio_input_failures '
                                   'enuma_vm_hid_reports enuma_vm_hid_errors',
"""
assert before.count(where)==1
after=before if item+where in before else before.replace(where,item+where)
compile(after,str(path),'exec')
if before!=after:
    print(''.join(difflib.unified_diff(before.splitlines(True),after.splitlines(True),n=1)))
    path.write_text(after)
assert path.read_text().count(item)==1
print('VM archive check ready for five additional strong symbols')
