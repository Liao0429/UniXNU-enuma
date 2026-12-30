"""Scan every complete raw byte stream and every distinct diagnostic line.
Replace only verified local build-root names and the RELEASE cache folder in the scan copy.
Original files are never modified. Scan whole original small logs separately."""
from pathlib import Path
import hashlib, re, json, sys, os, subprocess as sp, itertools
home=Path.home()
staging=home/'evidence/scan-index'
staging.mkdir(exist_ok=True,parents=True)
dirs=['native','native27','validation/build','verified-build/build','clean27/build','integration/build','acceptance/build']
common=b'/out/enuma/macos-27.3-26C5035r/enuma_macos/'
prefixes=[(str(home/n).encode()+common) for n in dirs]
redflags=re.compile(rb'PRIVATE KEY-----|\x00|gh[pousr]_[A-Za-z0-9]{33,}|github_pat_[a-zA-Z0-9_]{40,}|(?:AKIA|ASIA)[A-Z0-9]{16}|https?://[^\s/@]{1,80}:[^\s/@]{4,160}@|xox[baprs]-[a-zA-Z0-9-]{12,}|[0-9],[0-9]+,(?:[0-9]{1,3},){240}')
release=re.compile(rb'/fileset-reference/snapshot-[a-f0-9]{16}/')
def audit_raw(data,path):
    if redflags.search(data):
        raise ValueError('Review potential secret, binary data or dumped firmware in '+str(path))
def large_scan(paths,name):
    seen=set()
    prev={}
    checks={}
    for p in sorted(staging.glob('*.manifest')):
        obj=json.loads(p.read_text())
        if obj['complete']:
            prev.update(obj['log_sha256'])
            with (staging/obj['index']).open('rb') as f:
                seen.update(f)
    index=staging/(name+'.log')
    manifest=staging/(name+'.manifest')
    total=added=0
    with index.open('xb') as stream:
        for src in paths:
            data=src.read_bytes()
            h=hashlib.sha256(data).hexdigest()
            if h in prev.values():
                checks[str(src)]=h
                continue
            audit_raw(data,src)
            checks[str(src)]=h
            total+=len(data)
            for root in prefixes:
                if root in data:
                    data=data.replace(root,b'/local-enuma-build/')
            data=release.sub(b'/fileset-reference/working/',data)
            for line in data.splitlines(keepends=True):
                if not line.endswith(b'\n'):
                    line+=b'\n'
                if line not in seen:
                    stream.write(line)
                    added+=1
                    seen.add(line)
            print('Read full file',src.relative_to(home),'distinct lines so far',len(seen),flush=True)
    print('Full bytes',total,'new distinct lines',added,'scan bytes',index.stat().st_size,flush=True)
    data={'index':index.name,'log_sha256':checks,'complete':False}
    manifest.write_text(json.dumps(data,indent=2))
    if added:
        scan_path(index,staging/(name+'-scan.json'))
    data['complete']=True
    manifest.write_text(json.dumps(data,indent=2))
    return {**prev,**checks}
def scan_path(path,target,review=False):
    result=sp.run([home/'tools/gitleaks/gitleaks','dir',path,'--redact=100','--no-banner','--no-color',
            '--report-format','json','--report-path',target],check=False)
    findings=json.loads(target.read_text())
    assert result.returncode==int(bool(findings))
    if not review:
        assert findings==[]
    return findings
if __name__=='__main__':
    files=[p for run in sys.argv[2:] for p in sorted((home/'runs'/run).rglob('*.log')) if p.stat().st_size>=2**20]
    large_scan(files,sys.argv[1])
