"""Package exact logs and QMP screenshots only, never installation media or keys."""
from pathlib import Path
import argparse,hashlib,json,os,re,shutil,struct,sys,zipfile
from vm_media import private_platform_tokens,screen_text
home=Path.home()
lab=home/'lab'
sys.path.insert(0,str(home/'tmp'))
import check_log_text as audit
p=argparse.ArgumentParser(description=__doc__)
p.add_argument('name')
p.add_argument('--build',nargs='*',default=[])
p.add_argument('--boot',nargs='*',default=[])
p.add_argument('--fixtures',nargs='*',choices=('01','02'),default=[])
p.add_argument('--setup',action='store_true')
p.add_argument('--preview',action='store_true')
p.add_argument('--review-from')
p.add_argument('--jobs',nargs='*',default=[])
a=p.parse_args()
assert __debug__ and lab.resolve()==Path('/home/ubuntu/lab') and re.fullmatch('[a-z0-9-]+',a.name)
tree=lab/'build/out/enuma/macos-27.3-26C5035r/enuma_macos/tree'
audit.prefixes.append(str(lab/'build').encode()+audit.common)
out=lab/'evidence'
out.mkdir(exist_ok=True)
work=out/a.name
work.mkdir()
small=work/'small'
small.mkdir()
sources={}
checks={}
screens={}
large=[]
tokens=private_platform_tokens(a.boot)
def sha(f):
    with f.open('rb') as s:return hashlib.file_digest(s,'sha256').hexdigest()
def add(f):
    assert f.is_file() and f.resolve()==f and f.suffix in ('.png','.json','.log','.txt','.rc','.ranges'),f
    key=str(f.relative_to(home))
    assert key.startswith(('lab/logs/','lab/boot/','logs/p3-','lab/results/','lab/fixtures/','lab/inputs/','lab/policies/','lab/probes/')),key
    assert not any(x in key for x in ('private/','.pem','credentials','.dbr','.ipsw','/source/')),key
    if key in sources:return
    sources[key]=f
    if f.suffix=='.png':
        assert f.is_relative_to(lab/'boot') and re.fullmatch(r'(?:menu|handoff|last|panic|refused|frame|xnu-\d+|interaction-[a-z0-9-]+)\.png',f.name)
        d=f.read_bytes()
        assert d[:8]==b'\x89PNG\r\n\x1a\n' and d[12:16]==b'IHDR' and d[-8:-4]==b'IEND'
        checks[key]=hashlib.sha256(d).hexdigest()
        screens[key]=dict(size=struct.unpack('>II',d[16:24]),sha256=checks[key])
    elif f.stat().st_size>=1024**2:
        if tokens:
            with f.open('rb') as stream:
                tail=b''
                while piece:=stream.read(1024**2):
                    screen_text(tail+piece,tokens)
                    tail=piece[-64:]
        large.append(f)
    else:
        data=f.read_bytes()
        screen_text(data,tokens)
        audit.audit_raw(data,f)
        checks[key]=hashlib.sha256(data).hexdigest()
        target=small/key
        target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(f,target)
        assert sha(target)==checks[key]
def job(name):
    assert re.fullmatch(r'[a-z0-9-]+',name)
    for ext in ('.log','.rc'):add(home/'logs'/('p3-'+name+ext))
for name in a.build:
    assert re.fullmatch(r'r[0-9]+',name)
    job(name)
    for f in sorted((lab/'logs'/name).rglob('*')):
        if f.is_file():add(f)
for name in a.boot:
    assert re.fullmatch(r'b[0-9]+',name)
    for f in sorted((lab/'boot'/name).rglob('*')):
        if f.is_file():add(f)
for name in a.jobs:job(name)
for version in a.fixtures:
    for logfile in ('serial.log','audit.json'):add(lab/'fixtures'/('data-'+version)/logfile)
if a.setup:
    for f in sorted((home/'logs').glob('p3-*.rc')):
        if a.review_from and not (out/a.review_from/'small/logs'/f.name).is_file(): continue
        if not re.match(r'p3-(?:r[0-9]+|boot-|bundle-|pack-)',f.name):
            job(f.stem[3:])
    for f in sorted((lab/'results').glob('*.json')):add(f)
    for f in sorted((lab/'inputs').rglob('*.ranges')):add(f)
    add(lab/'inputs/ipsw.trustcache.json')
    for f in sorted((lab/'policies').glob('*/verification.json')):add(f)
    for f in sorted((lab/'fixtures').glob('*/serial.log')):add(f)
    for name in ('data-01/audit.json','template-01.json'):add(lab/'fixtures'/name)
report=work/'diagnostics-redacted.json'
print('Files',len(sources),'large',len(large),'PNG',len(screens),flush=True)
source_dir=small
if a.review_from:
    assert re.fullmatch('[a-z0-9-]+',a.review_from)
    previous=out/a.review_from
    source_dir=previous/'small'
    def index(folder):return {str(x.relative_to(folder)):sha(x) for x in folder.rglob('*') if x.is_file()}
    assert index(source_dir)==index(small)
    shutil.copyfile(previous/report.name,report)
    findings=json.loads(report.read_text())
    print('Rechecked every previously scanned small file by SHA256')
else:
    findings=audit.scan_path(small,report,review=True)
reviews=[]
for finding in findings:
    file=Path(finding['File'])
    if not file.is_absolute():file=home/file
    key=str(file.relative_to(source_dir))
    n=finding['StartLine']
    print('Review',finding['RuleID'],key,n,flush=True)
    assert finding['RuleID']=='generic-api-key' and n==finding['EndLine'],(key,n)
    src=sources[key]
    row=src.read_text().splitlines()[n-1].strip().removesuffix(',')
    if re.fullmatch(r'lab/policies/(OS|App|SystemOS)/verification\.json',key):
        value=sha(src.parent/'trusted-key.bin')
        assert row=='"trusted_key_sha256": "'+value+'"'
        reviews.append(dict(key=key,line=n,verdict='Recomputed fingerprint of the public verification anchor'))
        continue
    if re.fullmatch(r'lab/fixtures/(smoke|data)-\d+/serial\.log',key):
        assert re.fullmatch(r"\[\s*\d+\.\d+\] Loaded X.509 cert 'Build time autogenerated kernel key: [0-9a-f]{40}'",row)
        reviews.append(dict(key=key,line=n,verdict='Linux boot log X.509 public certificate identifier'))
        continue
    assert re.fullmatch(r'lab/logs/r[0-9]+/native/display\.json',key),(key,n)
    [(name,value)]=json.loads('{'+row+'}').items()
    assert name in ('drivers/AppleKeyStoreState/NativeKeyStoreEvents.cpp','kits/enuma/KeyStoreProbe.cpp')
    assert row==json.dumps(name)+': '+json.dumps(value)
    assert value==sha(tree/name)==json.loads(src.read_text())['source_sha256'][name]
    reviews.append(dict(key=key,line=n,file=name,verdict='exact recomputed SHA-256 of named source code',sha256=value))
if a.preview:sys.exit(0)
if large:
    raw=audit.large_scan(large,'desktop-'+a.name)
    for f in large:checks[str(f.relative_to(home))]=raw[str(f)]
assert sources.keys()==checks.keys()
extras={'scan-summary.json':json.dumps(dict(raw_files=len(checks),reviewed=reviews,screenshots=screens,large_files=len(large),
    audit='All text byte streams checked for secrets and binary content. Gitleaks scanned complete small files and distinct lines in large diagnostics with normalized build prefixes. Original logs retained.'),indent=2).encode(),
    'scans/diagnostics-redacted.json':report.read_bytes()}
large_report=audit.staging/('desktop-'+a.name+'-scan.json')
if large_report.exists():extras['scans/large-redacted.json']=large_report.read_bytes()
checks.update({k:hashlib.sha256(v).hexdigest() for k,v in extras.items()})
manifest=''.join(f'{checks[k]}  {k}\n' for k in sorted(checks))
archive=out/(a.name+'.zip')
with zipfile.ZipFile(archive,'x',zipfile.ZIP_DEFLATED,compresslevel=5,allowZip64=True) as z:
    for key,f in sorted(sources.items()):z.write(f,key)
    for key,v in extras.items():z.writestr(key,v)
    z.writestr('SHA256SUMS',manifest)
with zipfile.ZipFile(archive) as z:
    assert z.testzip() is None
    assert set(z.namelist())==set(checks)|{'SHA256SUMS'}
    for key in checks:
        with z.open(key) as f:assert hashlib.file_digest(f,'sha256').hexdigest()==checks[key],key
result=dict(filename=archive.name,sha256=sha(archive),bytes=archive.stat().st_size,files=len(checks)+1,
            input_bytes=sum(f.stat().st_size for f in sources.values()),screenshots=len(screens),verified=True)
print(json.dumps(result,indent=2))
with archive.with_suffix('.json').open('x') as f:json.dump(result,f,indent=2)
