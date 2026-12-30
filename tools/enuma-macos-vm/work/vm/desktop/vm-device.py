"""Derive a private VM device tree and strict audits from the already-patched tablet source."""
from pathlib import Path
import difflib, hashlib, json, os, re, shutil, sys, uuid
lab=Path.home()/'lab'
base=lab/'device'
vm=lab/'vm-device'
assert __debug__ and lab==Path('/home/ubuntu/lab') and lab.resolve()==lab
def edit(name,text):
    old=(base/name).read_text()
    path=vm/name
    assert path.resolve().is_relative_to(vm) and path.stat().st_nlink==1
    assert old!=text
    print(''.join(difflib.unified_diff(old.splitlines(True),text.splitlines(True),fromfile='a/'+name,tofile='b/'+name,n=2)))
    if name.endswith('.py'):compile(text,name,'exec')
    if old!=path.read_text() and text!=path.read_text():raise ValueError('VM copy diverged: '+name)
    if text!=path.read_text():path.write_text(text)
def once(t,a,b):
    assert t.count(a)==1,a
    return t.replace(a,b,1)
def hook(script,method,args):
    return "import runpy\n    runpy.run_path(str(Path.home()/'lab/tools/"+script+"'))['"+method+"']("+args+")"
if not vm.exists():shutil.copytree(base,vm,symlinks=True)
assert vm.is_dir() and vm.resolve()==vm and not (vm/'.git').exists()
seed=lab/'fixtures/data-01'
meta=json.loads((seed/'audit.json').read_text())
assert not meta['errors'] and hashlib.sha256((seed/'base.dbr').read_bytes()).hexdigest()==meta['encoded_sha256']
identity=str(uuid.UUID(meta['volume_uuid'])).upper()
name='configs/enuma_macos_defconfig'
t=(base/name).read_text()
t,n=re.subn(r'^CONFIG_XNU_OWNER_DATA_VOLUME_UUID=.*$',f'CONFIG_XNU_OWNER_DATA_VOLUME_UUID="{identity}"',t,flags=re.M)
assert n==1
edit(name,t)
name='scripts/build-pipa-ufs.py'
t=(base/name).read_text()
t=t[:t.index('    # Under native-ufs-root-noverify')]+t[t.index('    # Implement native_ufs_store_write_cached'):]
t=t[:t.index("        '__attribute__((weak)) int native_verified_block_root_authorized")]+"""        '}\\n'
    )

"""+t[t.index("    objcopy_str = "):]
t=once(t,"    for src, extra, late_stage in (","""    import runpy
    vm_block, vm_data, board_flags = runpy.run_path(str(Path.home()/'lab/tools/virtio-build.py'))['prepare'](ROOT,out,glue_cpp,ufs_compat_cpp)
    for src, extra, late_stage in (
        (vm_block, [*osx_flags, '-DNATIVE_VERIFIED_BLOCK=1','-DNATIVE_VERIFIED_BLOCK_MULTI_POLICY=1'], True),
        (vm_data, [*osx_flags], False),""")
t=once(t,"(ufs_compat_cpp, [*ufs_flags,","(ufs_compat_cpp, [*board_flags, *ufs_flags,")
edit(name,t)
name='scripts/build-verified-root-key.py'
t=(base/name).read_text()
t=once(t,'objs = []',"""import runpy
objs = [runpy.run_path(str(Path.home()/'lab/tools/virtio-policy.py'))['policies'](ROOT,out,anchor_c,key_bytes,c_record['arguments'][0])]""")
edit(name,t)
name='scripts/enuma_macos.py'
t=(base/name).read_text()
t=once(t,"'native_ufs_store_readv pipa_dpu_enable pipa_dpu_variant',","""'board_ufs_store_readv pipa_dpu_enable pipa_dpu_variant',
        'NativeVirtioBlock.late.o': 'native_verified_block_root_authorized native_verified_block_manifest_sha384 '
                                    'native_verified_block_volume_device native_virtio_verified_devices native_virtio_integrity_failures',
        'DataStore.o': 'native_ufs_store_read native_ufs_store_readv native_ufs_store_mode native_ufs_store_open '
                       'native_ufs_store_write native_ufs_store_write_cached native_ufs_store_sync native_ufs_store_gpt_check',
        'NativeRamBlock.late.o': 'native_ram_block_volume_seed',
        'PipaSourceStorageGlue.o': 'pipa_source_storage_probe',
        'OwnerKeyAnchor.o': 'verified_root_policies verified_root_policy_count verified_root_key',
        'VmReadOnlyPolicies.o': 'vm_media_OS vm_media_SystemOS vm_media_App',""")
t=once(t,"    expected = {'_' + name: obj","    archives.append(build / 'verified-root-key/libVerifiedRootKey.a')\n    expected = {'_' + name: obj")
edit(name,t)
print('VM source ready. New Data UUID',identity)
