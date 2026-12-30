"""Embed unmodified verified block manifests and the matching public trust anchor."""
import hashlib,json,os,shutil,struct,subprocess
from pathlib import Path
lab=Path.home()/'lab'
def policies(root,out,anchor,key,cc):
    assert __debug__ and lab==Path('/home/ubuntu/lab') and root.resolve().is_relative_to(lab/'build/out')
    assert os.environ.get('ENUMA_QEMU_LAB')=='1' and key!=bytes(len(key))
    p=lab/'policies'
    volumes=json.loads((lab/'results/volumes.json').read_text())
    rows=[]
    declarations=[]
    assembly=['.section __TEXT,__vmpolicy,regular']
    for name in ('OS','SystemOS','App'):
        d=p/name
        verified=json.loads((d/'verification.json').read_text())
        v=volumes[name]
        assert verified['image_sha256']==v['sha256'] and verified['volume_uuid']==v['uuid']
        assert verified['real_c_signature_and_block_verification'] and not verified['original_image_modified']
        assert verified['image_bytes']==v['bytes']==4096*verified['blocks_verified']
        assert (d/'trusted-key.bin').read_bytes()==key
        assert hashlib.sha256(key).hexdigest()==verified['trusted_key_sha256']
        payload=d/'manifest.bin'
        assert payload.stat().st_size==544+v['bytes']//4096*32
        with payload.open('rb') as stream:
            assert stream.read(160)==(d/'header.bin').read_bytes()
            assert stream.read(384)==(d/'signature.bin').read_bytes()
            assert hashlib.file_digest(stream,'sha256').hexdigest()==json.loads((d/'manifest.json').read_text())['hash_table_sha256']
        ident='vm_media_'+name
        length=payload.stat().st_size
        directive='.incbin "'+str(payload)+'"'
        if name=='OS':
            bundle=p/'os-only.vroot'
            prefix=struct.pack('<8s5Q',b'VROOTB01',1,1,48+length,48,length)
            assert length+48<=128<<20
            if not bundle.exists():
                with bundle.open('xb') as dest,payload.open('rb') as source:
                    dest.write(prefix)
                    shutil.copyfileobj(source,dest,length=1<<20)
            with bundle.open('rb') as stream,payload.open('rb') as orig:
                assert stream.read(len(prefix))==prefix
                assert hashlib.file_digest(stream,'sha256').digest()==hashlib.file_digest(orig,'sha256').digest()
            print('DarwinBoot OS policy bundle',bundle.stat().st_size,flush=True)
            length=544
            directive+=',0,544'
        assembly.extend(['.p2align 12','.globl _'+ident,'_'+ident+':',directive])
        declarations.append('extern const uint8_t '+ident+'[];')
        rows.append('{'+ident+','+str(length)+'ULL}')
        print('Policy',name,v['uuid'],length,flush=True)
    old=anchor.read_text()
    start=old.index('const struct NativeVerifiedBlockPolicy verified_root_policies[')
    end=old.index('volatile uint32_t native_verified_root_status')
    body='\n'.join(declarations)+'\nconst struct NativeVerifiedBlockPolicy verified_root_policies[3] = {'+','.join(rows)+'};\nconst uint64_t verified_root_policy_count = 3;\n'
    anchor.write_text(old[:start]+body+old[end:])
    asm=out/'VmReadOnlyPolicies.s'
    obj=asm.with_suffix('.o')
    asm.write_text('\n'.join(assembly)+'\n')
    subprocess.run([cc,'--target=arm64e-apple-ios27.0','-mkernel','-c',asm,'-o',obj],check=True)
    return obj
