"""Compose the board's genuine macOS IOHIDDevice with the pinned VirtIO queue.
Use a private staging directory for the compile and host report tests."""
from pathlib import Path
import argparse,json,os,re,subprocess,hashlib,shutil,sys
home=Path.home()
lab=home/'lab'
tools=lab/'tools'
tree=lab/'build/out/enuma/macos-27.3-26C5035r/enuma_macos/tree'
src=lab/'src/UniXNU-qemu'
p=argparse.ArgumentParser()
p.add_argument('trial')
p.add_argument('--install-vm',action='store_true')
args=p.parse_args()
assert __debug__ and lab==Path('/home/ubuntu/lab') and re.fullmatch('hid-[0-9]+',args.trial)
dest=lab/'probes'/args.trial
dest.mkdir()
def run(command,cwd=dest):subprocess.run(command,cwd=cwd,check=True)
def pinned(name):
    v=subprocess.check_output(['git','-C',src,'show','bd9c4a84cb8917aa58fe411689d0264d1c5473b7:package/'+name])
    assert (src/'package'/name).read_bytes()==v
    print('Pinned',name,hashlib.sha256(v).hexdigest())
    return v.decode()
def once(data,old,new):
    assert data.count(old)==1,old
    return data.replace(old,new)
keys=pinned('HidDevices.cpp').split('const uint8_t kUsages[128] = {',1)[1].split('};',1)[0]
usages=[0]*128
for k,v in re.findall(r'\[(\d+)\]\s*=\s*(0x[0-9a-f]+)',keys):usages[int(k)]=int(v,16)
for k in range(59,69):usages[k]=58+(k-59)
for k,v in {87:68,88:69,102:74,110:73,69:83,70:71,98:84,74:86,78:87,83:99,82:98,79:89,80:90,81:91,75:92,76:93,77:94,71:95,72:96,73:97,127:101}.items():usages[k]=v
assert usages[125]==227 and usages[28]==40
report='#include <stdint.h>\nstatic constexpr uint8_t kUsages[128]={'+','.join(map(str,usages))+'};\n'+(tools/'vm-reports.h').read_text().replace('#pragma once\n','')
(dest/'mac-reports.h').write_text(report)
run(['g++','-std=c++17','-Wall','-Wextra','-Werror','-I',dest,tools/'test-input.cpp','-o','test-input'])
run([dest/'test-input'])
print('PASS: evdev to HID report boundary, keys, modifiers, releases, coordinates, clicks and scrolling')
q=pinned('VirtioInput.cpp')
queue=q[q.index('struct Descriptor {'):q.index('// The pencil of the pointer:')]
dev=q[q.index('struct Device {'):q.index('    void publish() {')]
dev=dev[:dev.index('    uint32_t maxX')]+'    vmhid::Reports reports;\n'+dev[dev.index('    // Plain loads and stores only:'):]
dev=once(dev,'maxX = axisMaximum(kAbsX, 0x7fff); maxY = axisMaximum(kAbsY, 0x7fff);',
         'reports.maxX = axisMaximum(0, 0x7fff); reports.maxY = axisMaximum(1, 0x7fff);')
poll=q[q.index('    void poll() {'):q.index('Device devices[4];')]
poll=once(poll,'    void poll() {','''    void poll(PipaMacHidInput *target) {
        auto submit=[&](const uint8_t *report,unsigned length) {
            if (target->vmSubmit(report,length)) enuma_vm_hid_reports=enuma_vm_hid_reports+1;
            else enuma_vm_hid_errors=enuma_vm_hid_errors+1;
        };''')
poll=once(poll,'while (usedHeader()[1] != used) {','for (unsigned budget=kQueueSize; budget && usedHeader()[1]!=used; --budget) {')
poll=once(poll,'            ++used;','            uint32_t size=usedRing()[used % kQueueSize].length;\n            ++used;')
poll=once(poll,'            handle(event);','''            if (size==sizeof(event)) {
                native_virtio_input_events=native_virtio_input_events+1;
                reports.handle(event.type,event.code,event.value,submit);
            } else native_virtio_input_failures=native_virtio_input_failures+1;''')
board=lab/'device/package/PipaMacHidInput.cpp'
original=board.read_text()
body=once(original,'class PipaMacHidInput;', '''class PipaMacHidInput;
namespace enuma_input {
void start(PipaMacHidInput *, IOWorkLoop *);
void stop(PipaMacHidInput *, IOWorkLoop *);
}''')
body=once(body,'    static void userActivity() {', '''    bool vmSubmit(const uint8_t *report,unsigned length) {
        IOBufferMemoryDescriptor *buffer=IOBufferMemoryDescriptor::withBytes(report,length,kIODirectionNone);
        IOReturn result=buffer?handleReport(buffer,kIOHIDReportTypeInput,0):kIOReturnNoMemory;
        OSSafeReleaseNULL(buffer);
        return result==kIOReturnSuccess;
    }
    static void userActivity() {''')
body=once(body,'        gPenTarget = this;', '        gPenTarget = this;\n        enuma_input::start(this,inputLoop);')
body=once(body,'    void stop(IOService *provider) override {','    void stop(IOService *provider) override {\n        enuma_input::stop(this,inputLoop);')
body+='''
// VM transport derived from the BSD-2-Clause-Patent UniXNU-qemu VirtioInput.cpp.
#include <IOKit/IODeviceMemory.h>
#include <IOKit/IOLib.h>
#include <kern/task.h>
extern "C" {
volatile uint32_t native_virtio_input_devices, native_virtio_input_events, native_virtio_input_failures;
volatile uint32_t enuma_vm_hid_reports, enuma_vm_hid_errors;
}
'''+report+'''
namespace enuma_input {
constexpr unsigned kQueueSize=64;
constexpr uint32_t kDeviceInput=18;
'''+queue+dev+poll+(tools/'vm-input-io.inc').read_text()
target=dest/board.name
target.write_text(body)
record=json.loads((tree/'build/xnu/ios-obj/DEVELOPMENT_ARM64_BCM2837/iokit/DEVELOPMENT/IOPlatformExpert.cpo.json').read_text().strip().rstrip(','))
params=json.loads((tree/'build/pipa-ufs/PipaSourceStorageGlue.compile-command.json').read_text())
params[params.index('-o')+1]=str(dest/'PipaMacHidInput.o')
idx,=[i for i,x in enumerate(params) if x.endswith('PipaSourceStorageGlue.cpp')]
params[idx]=str(target)
params+=['-I',str(tree/'build/native-legacy-display/first-pass'),'-I',str(tree/'kits/enuma'),'-Wno-overloaded-virtual',
 '-Wno-unused-but-set-global','-Wno-deprecated-volatile','-Wno-deprecated-anon-enum-enum-conversion']
run(params,record['directory'])
print('PASS: macOS HID translation unit (ARM64e)',hashlib.sha256(target.read_bytes()).hexdigest())
if args.install_vm:
    vm=lab/'vm-device/package'/board.name
    assert vm.resolve()==vm and vm.stat().st_nlink==1 and vm.read_text()==original
    vm.write_text(body)
    print('Staged VM input in dedicated device copy, pending full ABI checks')
