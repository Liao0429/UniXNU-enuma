"""Package the local test harness only. No firmware, images, logs, guest identifiers or runtime configuration."""
import argparse,hashlib,json,re,zipfile
from pathlib import Path
root=Path(__file__).resolve().parent.parent
tools=root/'work/vm/desktop'
out=root/'outputs-desktop'
names="""audit-seed.py boot-events.py boot-lab.ps1 build-mount-check.sh build-seed-module.py
bundle-desktop.py crash-summary.py desktop_probe_helpers.py desktop-probe.py display-stream.py enuma_console.py
enuma_window.py get-members.py gop-efi.py gop-select.inc make-template.py make-writer.py
measure-space.py Open-Enuma.cmd prepare-hid.py pvg-host-build.sh pvg-prelink.py pvg-ubuntu.py
qmp-input.py qmp-logs.py scheduler-check.py
seed-vm.py session.py sign-volumes.py template-writer.c test-display.py test-input.cpp
test-media.py test-resume.py test-virtual-platform.py test-volumes.c trace_chunks.py
verify-volumes.py virtual-gpu-kc.py
virtio-build.py virtio-policy.inc virtio-policy.py virtio-probe.inc vm_media.py vm_overlay.py
vm_owner.py vm-device.py vm-hid-gate.py vm-input-io.inc vm-observe.py vm-reports.h volume-check.c""".split()
files=[tools/n for n in names]+[tools.parent/'qemu-8.2.2-smp-icount.patch',tools.parent/'check_log_text.py',
                               out/'verify-evidence.py',out/'package-source.py']
def digest(data):return hashlib.sha256(data).hexdigest()
def create(tag):
    if not __debug__ or not re.fullmatch(r'v\d\d',tag):raise ValueError('Choose a new revision like v01')
    dest=out/('enuma-desktop-tools-'+tag+'.zip')
    assert not dest.exists() and not dest.with_suffix('.json').exists()
    alltext={}
    for path in sorted(files):
        assert path.resolve()==path and path.is_file() and path.is_relative_to(root)
        data=path.read_bytes()
        name=path.relative_to(root).as_posix()
        assert len(data)<256*1024 and b'\0' not in data and b'-----BEGIN '+b'PRIVATE KEY' not in data and name not in alltext
        data.decode('utf-8-sig')
        if path.suffix=='.py':compile(data,name,'exec')
        alltext[name]=data
    manifest=''.join(digest(data)+'  '+name+'\n' for name,data in alltext.items())
    with zipfile.ZipFile(dest,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=9) as z:
        for name,data in alltext.items():z.writestr(name,data)
        z.writestr('SHA256SUMS',manifest)
    with zipfile.ZipFile(dest) as z:
        assert not z.testzip() and z.read('SHA256SUMS').decode()==manifest
        assert len(z.namelist())==len(alltext)+1
        assert all(z.read(n)==data for n,data in alltext.items())
    status=dict(filename=dest.name,source_files=len(alltext),bytes=dest.stat().st_size,
                sha256=digest(dest.read_bytes()),source_roundtrip=True)
    with dest.with_suffix('.json').open('x',encoding='utf-8') as f:json.dump(status,f,indent=2)
    print(status)
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('revision')
    create(p.parse_args().revision)
