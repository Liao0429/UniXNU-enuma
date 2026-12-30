"""Strict virtual-only graphics closure. Keep the tablet's pinned physical KC and R27 intact."""
from pathlib import Path
import hashlib,json,os,shlex,subprocess,sys,re
lab=Path.home()/'lab'
w=lab/'build/out/enuma/macos-27.3-26C5035r/enuma_macos'
kit=w/'tree/kits/XnuPrelink'
source,target=sys.argv[1:]
assert __debug__ and lab==lab.resolve()==Path('/home/ubuntu/lab')
assert all(re.fullmatch('r[0-9]{2,3}',x) for x in (source,target)) and source!=target
src=lab/'logs'/source
dest=lab/'logs'/target/'native'
assert dest.resolve()==dest
dest.mkdir(parents=True,exist_ok=False)
sys.path[:0]=[str(kit),str(lab/'vm-device/scripts')]
from kc_image import Image
from fileset_emit import prelink_info,dependency_closure
from enuma_macos import chained_imports,fileset_entries
def sha(path):
    with path.open('rb') as h:return hashlib.file_digest(h,'sha256').hexdigest()
def save(file,d):
    with (dest/file).open('x') as h:json.dump(d,h,indent=2)
def run():
    lines=(src/'console.log').read_text().splitlines()
    cmd,=[shlex.split(s) for s in lines if s.startswith('+ python3 ') and 'emit_prelink.py ' in s]
    assert cmd[2]==str(kit/'emit_prelink.py') and '--allow-missing' not in cmd
    physical=Path(cmd[cmd.index('--prelinked')+1])
    native=Path(cmd[cmd.index('--kernel')+1])
    virtual=lab/'inputs/ipsw/26C5035r/kernelcache.vma2.decompressed'
    assert physical.resolve()==lab/'inputs/ipsw/26C5035r/kernelcache.decompressed'
    assert native.resolve().is_relative_to(w) and virtual.resolve()==virtual
    orig=json.loads((src/'native/prelink.json').read_text())
    assert sha(physical)==orig['inputs']['kernelcache_sha256']=='d1003b5143ffd88439b4d45b6017f587171cfe6855660bed05370a2ea5db9fe9'
    assert sha(native)==orig['inputs']['native_sha256']
    assert sha(virtual)=='afaf59fa53f9345e092511e5e9f07b7a6c53a17ca29c596525f3837d9baa52a8'
    old=Image(physical.read_bytes())
    new=Image(virtual.read_bytes())
    # Preserve the original, mandatory Apple policy registration. Require the exact
    # same named export in both signed Apple inputs. No numerical fallback.
    registration,=[cmd[i+1] for i,v in enumerate(cmd) if v=='--early-security-init']
    policy,location=registration.split('=')
    assert policy=='com.apple.driver.AppleMobileFileIntegrity'
    def policy_entry(kc):
        im=Image(kc.data,kc.entries[policy][1])
        addr,=[k for k,n in im.symbols().items() if '_amfi_register_mac_policy' in n]
        return addr
    assert int(location,0)==policy_entry(old)
    official=policy_entry(new)
    print('Confirmed same mandatory Apple policy initializer in both collections')
    roots=[cmd[i+1] for i,v in enumerate(cmd) if v=='--root']
    assert set(orig['closure'])==set(dependency_closure(old,roots))
    available={e['CFBundleIdentifier'] for e in prelink_info(new)[1]['_PrelinkInfoDictionary']}
    platform={k for k in roots if not k.startswith('!') and k not in available}
    assert platform=={'com.apple.driver.'+s for s in ['AppleUSBXDCI','AppleARMWatchdogTimer','ApplePMGR','AppleCredentialManager']},platform
    gpu=['com.apple.driver.AppleParavirtGPUIOGPUFamily','com.apple.iokit.AppleParavirtIOSurface']
    vm=gpu+['com.apple.driver.AppleVPCredentialManager','com.apple.driver.AppleVPKeyStore']
    assert set(vm)<=available
    required=[k for k in roots if k not in platform]+vm
    closure=dependency_closure(new,required)
    assert set(orig['closure'])-platform<=closure
    assert all(k in closure for k in [*vm,policy,'com.apple.iokit.IOGPUFamily','com.apple.iokit.IOSurface'])
    print('Retained every shared dependency. Physical-only roots',sorted(platform))
    print('Additional virtual dependencies',sorted(closure-set(orig['closure'])))
    print('Virtual closure members',len(closure),'new exclusions',0)
    save('virtual-roots.json',dict(source=source,expected=sorted(closure),roots=required,
        physical_only=sorted(platform),additional=sorted(closure-set(orig['closure'])),driver_names=gpu))
    out=dest/'kernel.macho'
    args=[sys.executable,'-B',str(kit/'emit_prelink.py'),'--kernel',str(native),
          '--prelinked',str(virtual),'--slide=0']
    for k in required:args+=['--root',k]
    args+=['--early-security-init',policy+'='+hex(official),'--page-size','4096','--output',str(out)]
    print('Independent VM prelink',shlex.join(args),flush=True)
    proc=subprocess.run(args)
    if (dest/'kernel.json').is_file():
        proof=json.loads((dest/'kernel.json').read_text())
        save('prelink.json',proof)
        print('Unresolved',str(proof.get('missing'))[:500],'stubs',str(proof.get('stubbed'))[:150])
    proc.check_returncode()
    assert proof['mapping_complete'] and proof['candidate_written'] and not proof['allow_missing']
    assert proof['missing']=={} and proof['stubbed']=={} and proof['page_size']==4096
    assert proof['format']=='MH_FILESET' and proof['candidate_sha256']==sha(out)
    assert proof['inputs']['native_sha256']==sha(native) and proof['inputs']['kernelcache_sha256']==sha(virtual)
    assert set(proof['closure'])==closure
    members=fileset_entries(out)
    assert members==(closure & fileset_entries(virtual))|{'com.apple.kernel'} and set(vm)<=members
    assert chained_imports(out)==0
    audit=dict(candidate_bytes=out.stat().st_size,candidate_sha256=sha(out),closure_count=len(closure),
               fileset_entries=sorted(members),unresolved_references=0,stubbed_functions=0,
               collection_chained_imports=0,boot_verified=False)
    save('prelink-audit.json',audit)
    print('PASS full VM prelink. Entries',len(members),'closure',len(closure),
          'missing 0 stubs 0 chained imports 0',audit['candidate_sha256'])
run()
