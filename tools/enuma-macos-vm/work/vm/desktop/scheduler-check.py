"""Read only selected XNU scheduler fields in the local, pre-login QEMU experiment."""
from pathlib import Path
import collections,hashlib,json,re,subprocess,sys,time
from desktop_probe_helpers import connect
lab=Path.home()/'lab'
assert __debug__ and lab==lab.resolve()==Path('/home/ubuntu/lab')
run,rev=sys.argv[1:]
assert re.fullmatch(r'b[1-9]\d*',run) and re.fullmatch(r'r[1-9]\d*',rev)
out=lab/'boot'/run
assert out.resolve()==out and (out/'control.sock').is_socket()
boot=json.loads((out/'inputs.json').read_text())
pre=json.loads((lab/'logs'/rev/'native/prelink.json').read_text())
assert boot['hashes']['EFI/UniXNU/Payloads/kernel.macho']==pre['candidate_sha256']
assert 'exec-log=1' in boot['config'] and 'tcg,thread=single' in boot['command']
native=Path(pre['native'])
obj=native.parent
src=obj.parents[3]/'.cache/xnu-work'
assert obj.resolve().is_relative_to(lab/'build') and src.is_dir()
with native.open('rb') as f:assert hashlib.file_digest(f,'sha256').hexdigest()==pre['inputs']['native_sha256']
def command(*args):return subprocess.check_output(args,text=True)
def fields(key,relative,names):
    binary=obj/relative
    matches=command('llvm-dwarfdump','--name='+key,binary)
    match=re.search(r'(?m)^(0x[0-9a-f]+):\s+DW_TAG_structure_type\s+DW_AT_name\s+\("'+key+r'"\)\s+DW_AT_byte_size\s+\((0x[\da-f]+)\)',matches)
    assert match,key
    size=int(match[2],16)
    dump=command('llvm-dwarfdump','--debug-info='+match[1],'--show-children','--recurse-depth=1',binary)
    result={}
    for member in re.split(r'(?m)^0x[\da-f]+:',dump):
        name=re.search(r'DW_AT_name\s+\("(\w+)"\)',member)
        if not name or name[1] not in names:continue
        offset=int(re.search(r'DW_AT_data_member_location\s+\((0x[0-9a-f]+)\)',member)[1],16)
        assert 0<=offset<=size-names[name[1]]
        result[name[1]]=(offset,names[name[1]])
    assert set(names)==set(result),(key,set(names)-set(result))
    return size,result
psize,proc=fields('proc','bsd/DEVELOPMENT/kern_proc.o',dict(p_pid=4,p_stat=1))
_,task=fields('task','osfmk/DEVELOPMENT/task.o',dict(threads=8,thread_count=4,active_thread_count=4,suspend_count=4,user_stop_count=4))
tsize,thread=fields('thread','osfmk/DEVELOPMENT/sched_prim.o',dict(state=4,c_switch=4,block_hint=1,task_threads=8,continuation=8,last_run_time=8,thread_id=8,syscalls_unix=4,syscalls_mach=4))
_,uthread=fields('uthread','bsd/DEVELOPMENT/kern_synch.o',dict(syscall_code=2,uu_wmesg=8))
assert 'return (struct uthread *)((uintptr_t)th + sizeof(struct thread));' in (src/'osfmk/kern/bsd_kern.c').read_text()
syscalls={int(n):name for n,name in re.findall(r'(?m)^(\d+)\s+\w+\s+\w+\s+\{\s+\w+\s+(\w+)\(', (src/'bsd/kern/syscalls.master').read_text())}
proc_header=(src/'bsd/sys/proc_internal.h').read_text()
assert re.search(r'struct proc\s*\{\s*union\s*\{\s*LIST_ENTRY\(proc\)\s+p_list;',proc_header)
assert 'return (task_t)((uintptr_t)proc + proc_struct_size);' in (src/'bsd/kern/kern_proc.c').read_text()
hints={int(n,16):s for s,n in re.findall(r'kThreadWait(\w+)\s*=\s*(0x[\da-fA-F]+)',(src/'osfmk/kern/block_hint.h').read_text())}
assert hints[2]=='PortReceive' and max(hints)<256
locations={}
continuations={}
layout=pre['statistics']['segment_layout']
for line in command('llvm-nm','-nm',native).splitlines():
    items=line.split()
    if len(items)<4 or not items[1].startswith('(__'):continue
    key=items[-1]
    seg=items[1][1:].split(',')[0]
    if seg=='__DATA' and key in ('_allproc','_proc_struct_size'):table=locations
    elif seg=='__TEXT_EXEC':table=continuations
    else:continue
    old,new,size=(int(layout[seg][k],16) for k in ('old','new','size'))
    addr=int(items[0],16)-old
    if 0<=addr<size:
        if table is locations:locations[key]=new+addr
        else:continuations[new+addr]=key[:96]
assert len(locations)==2
# Resolve only constant wait labels in the local compiler output. Never follow
# pointers to runtime strings in the guest or collect syscall arguments.
headers=command('llvm-objdump','--macho','--private-headers',native)
literal=re.search(r'sectname __cstring\s+segname __TEXT\s+addr (0x[0-9a-f]+)\s+size (0x[0-9a-f]+)\s+offset (\d+)',headers)
assert literal
addr,extent,offset=int(literal[1],16),int(literal[2],16),int(literal[3])
base=addr-int(layout['__TEXT']['old'],16)+int(layout['__TEXT']['new'],16)
with native.open('rb') as binary:
    binary.seek(offset)
    text=binary.read(extent)
def wait_label(pointer):
    if pointer==0:return None
    i=pointer-base
    if 0<=i<extent:
        value=text[i:i+80].partition(b'\0')[0]
        if re.fullmatch(rb'[\w :./-]{1,64}',value):return value.decode('ascii')
    return 'Other'
# Resolve names from the exec log alone. Never read process memory, names, arguments or stacks.
wanted={'WindowServer','loginwindow','opendirectoryd','runningboardd','launchd','securityd','logind','hidd','corebrightnessd','UserEventAgent','coreauthd','authd','notifyd','configd','logd','systemkeychain','lsd','IOHIDEventSystem'}
log=(out/'console-ring-01.log').read_text(errors='replace')
assert not any(' '+x in log for x in ('Setup Assistant','Dock\n','Finder\n'))
pids={1:'launchd'}
for action,pid,name in re.findall(r'(exec|exit): pid (\d+) ([A-Za-z0-9_.-]+)',log):
    pid=int(pid)
    if action=='exec':
        pids.pop(pid,None)
        if name in wanted:pids[pid]=name
    elif pids.get(pid)==name:pids.pop(pid)
assert 'WindowServer' in pids.values()
def valid(ptr):
    if not 0xfffffff000000000<=ptr<0xfffffffffffffff0 or ptr%8:
        raise ValueError('Invalid scheduler list')
def snapshot(call):
    def scalar(a,w):
        fmt={1:'b',2:'h',4:'w',8:'g'}[w]
        result=call('human-monitor-command',**{'command-line':f'x /1{fmt}x 0x{a:x}'})
        match=re.search(r'\b0x([0-9a-fA-F]+)\s*$',result)
        if not match or len(match[1])>2*w:raise ValueError('Unavailable scheduler field')
        return int(match[1],16)
    def field(base,schema,name):
        valid(base)
        off,width=schema[name]
        return scalar(base+off,width)
    if scalar(locations['_proc_struct_size'],8)!=psize:raise ValueError('Layout check failed')
    ptr=scalar(locations['_allproc'],8)
    observed={}
    visited=set()
    while ptr:
        valid(ptr)
        if ptr in visited or len(visited)>=1024:raise ValueError('Inconsistent process queue')
        visited.add(ptr)
        pid=field(ptr,proc,'p_pid')
        if pid in pids:
            t=ptr+psize
            state={k:field(t,task,k) for k in task if k!='threads'}
            count=state['thread_count']
            if count>256:raise ValueError('Inconsistent thread count')
            state.update(name=pids[pid],status=field(ptr,proc,'p_stat'),workers=[])
            node=field(t,task,'threads')
            for index in range(count):
                valid(node)
                if node==t+task['threads'][0]:raise ValueError('Unexpected end of queue')
                stats={k:field(node,thread,k) for k in thread if k not in ('continuation','task_threads')}
                stats['block_hint']=hints.get(stats['block_hint'],'Unknown')
                pc=field(node,thread,'continuation')
                stats['resume']=continuations.get(pc,'Other' if pc else 'None')
                callid=field(node+tsize,uthread,'syscall_code')
                stats['bsd_last']=syscalls.get(callid,str(callid))
                stats['sleep_label']=wait_label(field(node+tsize,uthread,'uu_wmesg'))
                state['workers'].append(stats)
                node=field(node,thread,'task_threads')
            if node!=t+task['threads'][0]:raise ValueError('Inconsistent task queue')
            observed[pid]=state
        ptr=scalar(ptr,8)
    if 'WindowServer' not in {v['name'] for v in observed.values()}:raise ValueError('No live WindowServer')
    return observed
with connect(out) as call:
    for attempt in range(10):
        if not call('query-status')['running']:
            time.sleep(.2)
            continue
        start=time.monotonic()
        call('stop')
        try:data=snapshot(call)
        except ValueError as e:
            print(type(e).__name__,str(e),flush=True)
            data=None
        finally:call('cont')
        duration=time.monotonic()-start
        if data:break
        time.sleep(.15)
    else:raise ValueError('No consistent task sample')
stamp=time.time_ns()
result=dict(utc=time.strftime('%FT%TZ',time.gmtime()),elapsed_ms=round(duration*1000),kernel_sha256=pre['candidate_sha256'],boot=run,observed=data)
with (out/f'scheduler-{stamp}.json').open('x') as fp:json.dump(result,fp,indent=2)
print('Scheduler state.',len(data),'processes, guest resumed after',result['elapsed_ms'],'ms')
for pid,row in data.items():
    waits=collections.Counter((s['block_hint'],s['resume']) for s in row['workers'])
    first=row['workers'][0] if row['workers'] else None
    print(pid,row['name'],row['thread_count'],row['suspend_count'],row['user_stop_count'],first and (first['c_switch'],first['state'],first['block_hint'],first['resume']),waits.most_common(3))
