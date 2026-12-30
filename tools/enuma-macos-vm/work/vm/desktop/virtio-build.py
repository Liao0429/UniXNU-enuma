"""VM-only additions to the pinned source-storage builder. No device repo edits."""
import hashlib, json, os, subprocess
from pathlib import Path
lab=Path.home()/'lab'
def once(text,old,new):
    assert text.count(old)==1,old
    return text.replace(old,new,1)
def prepare(root,out,glue,ufs):
    assert __debug__ and lab==Path('/home/ubuntu/lab') and root.resolve().is_relative_to(lab/'build/out')
    assert os.environ.get('ENUMA_QEMU_LAB')=='1'
    q=lab/'src/UniXNU-qemu'
    rev=subprocess.check_output(['git','-C',q,'rev-parse','HEAD'],text=True).strip()
    assert rev=='bd9c4a84cb8917aa58fe411689d0264d1c5473b7'
    store=q/'package/DataStore.cpp'
    stock=subprocess.check_output(['git','-C',q,'show','HEAD:package/DataStore.cpp'])
    assert store.read_bytes()==stock
    print('Source of owner-data adapter',rev,hashlib.sha256(stock).hexdigest())
    store=out/'DataStore.cpp'
    store.write_text(once(stock.decode(),'min(count - done, kTransfer / kBlock)','IOMin(count - done, kTransfer / kBlock)'))
    # Keep the board UFS diagnostics. All Data operations are supplied by the
    # actual VirtIO writable device with serial owner-data in this VM only.
    names='mode open read readv write write_cached sync gpt_check'.split()
    flags=['-Dnative_ufs_store_'+n+'=board_ufs_store_'+n for n in names]
    text=glue.read_text()
    assert 'native_verified_block_root_authorized' not in text
    text=once(text,'#include <IOKit/IOLib.h>','#include <IOKit/IOLib.h>\n#include <IOKit/IODeviceMemory.h>')
    text=text[:text.index('static void kick_service_matching(')]+(lab/'tools/virtio-probe.inc').read_text()+'\n'+text[text.index('void pipa_source_storage_probe(void) {'):]
    text=once(text,'    pipa_ufs_static_init();','    pipa_ufs_static_init();\n    enuma_virtio_init();')
    text=text[:text.index('        kick_service_matching(')]+'        probe_virtio_media();\n'+text[text.index('        IOService *res = IOService::getResourceService();'):]
    text=once(text,'        if (obj) obj->release();','        if (obj) obj->release();\n        IOLog("EnumaVM: owner-data stage=%u bytes=%llu\\n",native_data_store_stage,(unsigned long long)native_data_store_bytes);')
    assert 'noverify' not in text and 'weak' not in text
    glue.write_text(text)
    source=root/'drivers/VirtioMmioBlock/NativeVirtioBlock.cpp'
    text=source.read_text()
    text=once(text,'bool NativeVirtioBlock::configureVerification()', (lab/'tools/virtio-policy.inc').read_text()+'\nbool NativeVirtioBlock::configureVerification()')
    text=once(text,'  vm_size_t tableBytes = round_page','  if (!resolveVmPolicy(manifest, manifestBytes)) return false;\n  vm_size_t tableBytes = round_page' )
    text=once(text,'#include <vm/vm_kern.h>','#include <vm/vm_kern.h>\n#include <vm/vm_kern_xnu.h>')
    text=once(text,'#include <vm/vm_map.h>','#include <vm/vm_map.h>\nextern "C" kern_return_t vm_map_protect(vm_map_t, vm_map_offset_t, vm_map_offset_t, boolean_t, vm_prot_t);')
    text=once(text,'VM_PROT_READ, TRUE) != KERN_SUCCESS','TRUE, VM_PROT_READ) != KERN_SUCCESS')
    text=once(text,'  ownsDevice = true;','  write32(0x14, 0);\n  if (!(read32(0x10) & (1u << 5))) return false;\n  ownsDevice = true;')
    text=once(text,'  if (!gate || !configureQueue()) return false;','  if (!gate || !configureQueue()) { IOLog("EnumaVM: queue setup failed\\n"); return false; }')
    text=once(text,'  if (!configureVerification()) return false;','  if (!configureVerification()) { IOLog("EnumaVM: verification setup failed, sectors=%llu\\n",(unsigned long long)capacity); return false; }')
    assert 'vr_verify_block(' in text and 'vr_open(' in text and 'kIOReturnNotWritable' in text
    dest=out/source.name
    dest.write_text(text)
    return dest,store,flags
