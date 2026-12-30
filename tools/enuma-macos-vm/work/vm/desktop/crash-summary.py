"""Inspect only macOS diagnostic reports from this test VM. No CPU state dumps, input or credentials."""
from pathlib import Path
import fcntl,hashlib,json,os,re,subprocess,sys,time
from desktop_probe_helpers import connect
from vm_overlay import inspect,lab,core,B
from vm_media import document,digest,private_platform_tokens,screen_text
assert __debug__ and lab==lab.resolve()==Path('/home/ubuntu/lab')
run=sys.argv[1]
assert re.fullmatch(r'b[1-9][0-9]+',run)
boot=lab/'boot'/run
assert boot.resolve()==boot and boot.is_dir()
vol=document(boot/'volumes.json')
src=lab/'fixtures'/('store-'+run+'.raw')
assert src.resolve()==src and src.stat().st_nlink==1 and vol['writable']==str(src)
home=lab/'fixtures/data-02'
meta=document(home/'audit.json')
seed=home/'base.dbr'
assert meta==vol['template'] and digest(seed)==meta['encoded_sha256']
assert meta['bytes']==16<<30 and src.stat().st_size==vol['store_bytes']==meta['bytes']+(1<<20)
sys.path[:0]=[str(core/'scripts'),str(core/'drivers/DarwinBoot/Test')]
import packed_ramdisk
tokens=private_platform_tokens([run])
logical,parts=packed_ramdisk.regions(seed.read_bytes())
assert logical==meta['bytes']
def snapshot(dest):
    dest.truncate(logical)
    for offset,data in parts:
        assert offset>=0 and offset+len(data)<=logical
        dest.seek(offset)
        dest.write(data)
    def capture():
        stamp=src.stat().st_mtime_ns
        block,bitmap,first,ranges,stats=inspect(src,meta)
        assert stats['present_bytes']<1536<<20
        h=hashlib.sha256(block+bitmap)
        with src.open('rb') as raw:
            for pos,n in ranges:
                raw.seek((pos+first)*B)
                data=raw.read(n*B)
                assert len(data)==n*B and (pos+n)*B<=logical
                h.update(data)
                dest.seek(pos*B)
                dest.write(data)
            raw.seek(0)
            assert raw.read(B+len(bitmap))==block+bitmap and src.stat().st_mtime_ns==stamp
        return h,block,bitmap,ranges,stats
    if (boot/'control.sock').is_socket():
        with connect(boot) as call:
            if not call('query-status')['running']:raise RuntimeError('Wait for previous sample')
            disks={d['device']:d['inserted']['file'] for d in call('query-block') if d.get('inserted')}
            if disks['store']!=str(src):raise RuntimeError('Different store attached')
            start=time.monotonic()
            call('stop')
            try:
                assert not call('query-status')['running']
                capture_data=capture()
            finally:call('cont')
            print('Guest resumed, pause in ms',round((time.monotonic()-start)*1000))
    else:
        assert (boot/'result.json').is_file()
        capture_data=capture()
    expected,block,bitmap,ranges,stats=capture_data
    dest.flush()
    check=hashlib.sha256(block+bitmap)
    for pos,n in ranges:
        dest.seek(pos*B)
        data=dest.read(n*B)
        assert len(data)==n*B
        check.update(data)
    assert check.digest()==expected.digest()
    dest.seek(32)
    assert dest.read(4)==b'NXSB'
    print('Validated APFS snapshot in anonymous memory',stats['present_pages'],'committed pages',expected.hexdigest())
def emit(value):
    text=json.dumps(value,ensure_ascii=False)
    screen_text(text.encode(),tokens)
    print(text)
def summarize(file):
    assert file.stat().st_size<=12<<20 and file.is_file() and not file.is_symlink()
    raw=file.read_bytes()
    meta,sep,payload=raw.partition(b'\n')
    try:d=json.loads(payload if sep and payload.lstrip().startswith(b'{') else raw)
    except (ValueError,UnicodeError):
        print('Incomplete or non-JSON crash report. Bytes',len(raw))
        return
    process=d.get('procName','')
    if process not in ('WindowServer','loginwindow','Setup Assistant','Finder','Dock','hidd','ReportCrash'):return
    exc=d.get('exception',{})
    term=d.get('termination',{})
    summary=dict(process=process,pid=d.get('pid'),sha256=hashlib.sha256(raw).hexdigest(),bytes=len(raw),
                 signal=exc.get('signal'),type=exc.get('type'),namespace=term.get('namespace'),
                 code=term.get('code'),indicator=term.get('indicator'))
    emit(summary)
    images=d.get('usedImages',[])
    threads=d.get('threads',[])
    for index,thread in enumerate(threads):
        if not thread.get('triggered') and index!=d.get('faultingThread'):continue
        for item in thread.get('frames',[])[:28]:
            img=item.get('imageIndex',-1)
            name=images[img].get('name','unknown') if 0<=img<len(images) else 'unknown'
            emit([name,item.get('symbol','?')[:152],item.get('symbolLocation'),item.get('imageOffset')])
    for what,lines in (d.get('asi') or {}).items():
        for message in lines[:3]:
            if not isinstance(message,str):continue
            clean=re.sub(r'0x[0-9A-Fa-f]{7,}|[0-9a-fA-F-]{32,}','<id>',message.strip())
            clean=re.sub(r'/Users/[^\s]+','<home>',clean)
            if re.search('token|pass(word|phrase)|secret|keychain|@|cookie',clean,re.I):continue
            emit(['diagnostic',what[:42],clean[:300]])
def event_counts(file):
    # Record only known driver names and status markers from the blank test VM.
    # Strings in tracev3 may refer to a process indirectly. They are not backtraces.
    if file.is_symlink() or not file.is_file() or file.stat().st_size>32<<20:return
    raw=file.read_bytes()
    counter={k:0 for k in (b'WindowServer',b'WSSystemCanCompositeWithMetal',b'CoreDisplay',
        b'Software compositor activated',b'SkyLight',b'AppleParavirtGPU',b'AppleMetal',
        b'IOGPU',b'MTLCreateSystemDefaultDevice',b'IOAccel',b'SIGABRT',b'No Metal device',
        b'GPU not found',b'IOMobileFramebuffer',b'ReportCrash',b'Logging Crash Report')}
    def scan(data):
        for k in counter:counter[k]+=data.count(k)
    blocks=errors=0
    if file.suffix=='.tracev3':
        from trace_chunks import records,chunkset,catalog_pids
        import struct
        pids={}
        no_gpu={}
        wids={int(v) for v in re.findall(r'exec: pid (\d+) WindowServer\b',(boot/'console-ring-01.log').read_text(errors='ignore'))}
        formats={}
        matched=set()
        tracepoints=0
        parsed=0
        for kind,_,data in records(raw):
            if kind==0x600b:
                pids=catalog_pids(data)
                continue
            if kind!=0x600d:continue
            code=data[:4].hex()
            formats[code]=formats.get(code,0)+1
            try:decoded=chunkset(data)
            except ValueError:
                errors+=1
                continue
            blocks+=1
            for tag,_,payload in records(decoded):
                if tag!=0x6001 or len(payload)<32:continue
                stop=min(16+int.from_bytes(payload[16:18],'little'),len(payload))
                public=payload[32:stop]
                scan(public)
                parsed+=1
                at=0
                while at+24<=len(public):
                    n=int.from_bytes(public[at+22:at+24],'little')
                    if public[at]==0 or at+24+n>len(public):break
                    point=public[at+24:at+24+n]
                    if b'No suitable Metal devices present after 30 seconds.' in point:
                        pid=pids.get(struct.unpack_from('<QI',payload),'unknown')
                        no_gpu[pid]=no_gpu.get(pid,0)+1
                    at+=24+((n+7)&~7)
                    tracepoints+=1
                    for part in re.findall(rb'[ -~]{6,}',point):
                        if not re.search(rb'CoreDisplay|SkyLight|IOMobileFramebuffer|[Mm]etal [Dd]evice|WindowServer|WSSystem|SIGABRT|IOGPU|ReportCrashService|^CGX|^CGS[A-Z]|[Cc]omposit(or|ing)',part):continue
                        s=part.decode('ascii')
                        if re.search('token|user|pass(word|phrase)|secret|keychain|@|cookie|credential|account|hostid|login|apikey|/home|^https?|url=|serial|auth|network|identity',s,re.I):continue
                        if not re.search('SkyLight|CoreDisplay|SIGABRT|[Ff]ail|assert|abort|crash|[Ee]rror|[Mm]etal|WSSystem|composit|missing|invalid|cannot|exception|exited|[Dd]enied|[Uu]nsupported',s):continue
                        s=re.sub(r'[0-9a-fA-F-]{16,}|0x[0-9A-Fa-f]{7,}|[0-9]{8,}|[a-zA-Z0-9+/=]{42,}','<id>',s.strip())
                        if len(s)<=275 and len(matched)<40:matched.add(s)
        print('Trace formats',formats)
        print('Public firehose sections',parsed,'tracepoints',tracepoints)
        for pid,count in no_gpu.items():
            print('Metal timeout',count,'pid',pid,'verified WindowServer exec',pid in wids)
        for s in sorted(matched):emit(['public diagnostic',s])
    else:scan(raw)
    print('Diagnostic markers only',file.suffix,len(raw),blocks,errors,{k.decode():v for k,v in counter.items() if v})
def report(root):
    found=0
    checked=set()
    for sub in ['Library/Logs/DiagnosticReports','Library/Logs/DiagnosticReports/Retired','private/var/mobile/Library/Logs/CrashReporter','private/var/root/Library/Logs/DiagnosticReports','private/var/log/DiagnosticMessages','private/var/db/diagnostics/Persist']:
        folder=root/sub
        if not folder.is_dir() or not folder.resolve().is_relative_to(root):continue
        entries=list(folder.iterdir())
        print(sub,len(entries),'entries',sum(f.lstat().st_size for f in entries),'bytes')
        for file in entries:
            if sub=='Library/Logs/DiagnosticReports':
                print('Report category',('dir' if file.is_dir() else 'file'),file.lstat().st_size,
                      next((s for s in ('WindowServer','ReportCrash','loginwindow','Retired','ProxiedDevice','Diagnostic') if file.name.startswith(s)),'other'),
                      file.suffix if file.suffix in ('.ips','.log','.spin','.diag','.crash') else 'other')
            if not file.name.startswith(('WindowServer','loginwindow','Setup Assistant','Finder-','Dock-','hidd-','ReportCrash')):continue
            if file.suffix!='.ips':continue
            summarize(file)
            checked.add(file)
            found+=1
    for top in ('Library/Logs','private/var/db/diagnostics','private/var/db/CrashReporter','private/var/db/analyticsd','private/var/log','private/var/root/Library/Logs','private/var/tmp','private/var/folders'):
        tree=root/top
        if not tree.is_dir() or not tree.resolve().is_relative_to(root):continue
        totals={}
        for base,_,names in os.walk(tree,followlinks=False):
            for name in names:
                file=type(root)(base)/name
                if file.is_symlink() or not file.is_file():continue
                suffix=file.suffix
                if (suffix=='.tracev3' and top=='private/var/db/diagnostics') or (top=='private/var/log' and file.name in ('system.log','windowserver.log','install.log')):
                    event_counts(file)
                if suffix not in ('.ips','.crash','.ipsw','.tracev3','.log','.panic','.spin','.diag','.tmp','.ips.synced'):continue
                row=totals.setdefault(suffix,[0,0])
                row[0]+=1
                row[1]+=file.stat().st_size
                if name.startswith(('WindowServer','loginwindow','Setup Assistant','Finder-','Dock-','hidd-','ReportCrash')) and suffix=='.ips' and file not in checked:
                    summarize(file)
                    checked.add(file)
                    found+=1
        if totals:print('Report types',top,totals)
    print('UI crash reports located',found)
mount=lab/'probes'/('reports-'+run)
assert mount.resolve()==mount
mount.mkdir(exist_ok=True)
assert not mount.is_mount() and not any(mount.iterdir())
with os.fdopen(os.memfd_create('enuma-diagnostic-read',os.MFD_CLOEXEC|os.MFD_ALLOW_SEALING),'w+b') as dest:
    snapshot(dest)
    fd=dest.fileno()
    fcntl.fcntl(fd,fcntl.F_ADD_SEALS,fcntl.F_SEAL_WRITE|fcntl.F_SEAL_SHRINK|fcntl.F_SEAL_GROW)
    path='/proc/%d/fd/%d'%(os.getpid(),fd)
    try:
        subprocess.run([lab/'apps/apfs-build/apfs-fuse','-o','ro',path,mount],check=True,timeout=10,stdin=subprocess.DEVNULL)
        flags=subprocess.check_output(['findmnt','-n','-M',mount,'-o','OPTIONS'],text=True)
        assert mount.is_mount() and 'ro' in flags.strip().split(',')
        report(mount/'root')
    finally:
        if mount.is_mount():
            pathnow=subprocess.check_output(['findmnt','-n','-M',mount,'-o','SOURCE'],text=True).strip()
            if pathnow!=path:raise RuntimeError('Unexpected mount source')
            subprocess.run(['fusermount3','-u',mount],check=True)
        assert not mount.is_mount()
print('Transient diagnostic view closed. Source opened read-only.')
