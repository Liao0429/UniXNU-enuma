"""Validate local-only VM seeds completely in RAM. No platform identifiers in test output."""
import runpy
from vm_media import lab,virtual_identity,digest,document
assert __debug__ and lab==lab.resolve()
api=runpy.run_path(str(lab/'src/UniXNU-qemu/scripts/make-qemu-adt.py'))
parse,child,serialize=(api[k] for k in ('parse','child','serialize'))
def old(n):
    path=lab/'esp'/n/'EFI/UniXNU/Payloads/kernel.macho.adt'
    assert path.resolve()==path and document(lab/'boot'/n/'inputs.json')['hashes']['EFI/UniXNU/Payloads/kernel.macho.adt']==digest(path)
    data=path.read_bytes()
    root,end=parse(data)
    assert end==len(data) and serialize(root)==data
    return root,child(root,'chosen')
for n in ('b57','b58','b59'):
    root,chosen=old(n)
    original=list(chosen[1])
    assert not any(x[0] in ('unique-chip-id','chip-id') for x in original)
    virtual_identity(chosen)
    check,consumed=parse(serialize(root))
    assert consumed==len(serialize(root)) and check==root
    assert chosen[1][:-2]==original
    assert [(k,len(v)) for k,v in chosen[1][-2:]]==[('unique-chip-id',8),('chip-id',4)]
    _,blank=old(n)
    virtual_identity(blank,chosen)
    assert blank==chosen
    _,fresh=old(n)
    virtual_identity(fresh)
    assert fresh!=chosen
    print(n,'baseline has neither field. Both lengths correct, binary roundtrip, independent new VM and stable restore verified.')
for invalid in (['chosen',[],[]],['chosen',[('unique-chip-id',b'A'*8)],[]],
                ['chosen',[('unique-chip-id',b'B'*7),('chip-id',b'C'*4)],[]],
                ['chosen',chosen[1]+chosen[1][-1:],[]],['chosen',[('unique-chip-id',bytes(8)),('chip-id',bytes(4))],[]]):
    _,blank=old('b59')
    before=serialize(blank)
    try:virtual_identity(blank,invalid)
    except ValueError:pass
    else:raise AssertionError('Bad reference accepted')
    assert before==serialize(blank)
try:virtual_identity(chosen)
except ValueError:pass
else:raise AssertionError('Existing identity unexpectedly replaced')
print('6 negative checks passed. No files written or values emitted.')
