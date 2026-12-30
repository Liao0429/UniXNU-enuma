"""Account for the local project's Windows disk usage without reading VM contents or touching other projects."""
import collections,ctypes,datetime,json,os,pathlib,shutil,sys
from ctypes import wintypes
assert os.name=='nt' and __debug__
size=ctypes.WinDLL("kernel32",use_last_error=True).GetCompressedFileSizeW
size.argtypes=(wintypes.LPCWSTR,ctypes.POINTER(wintypes.DWORD))
size.restype=wintypes.DWORD
class StandardInfo(ctypes.Structure):
    _fields_=[('allocated',ctypes.c_int64),('end',ctypes.c_int64),('links',wintypes.DWORD),
              ('delete_pending',ctypes.c_ubyte),('directory',ctypes.c_ubyte)]
kernel=ctypes.WinDLL('kernel32',use_last_error=True)
kernel.CreateFileW.restype=wintypes.HANDLE
kernel.CreateFileW.argtypes=[wintypes.LPCWSTR,wintypes.DWORD,wintypes.DWORD,ctypes.c_void_p,
                            wintypes.DWORD,wintypes.DWORD,wintypes.HANDLE]
kernel.CloseHandle.argtypes=[wintypes.HANDLE]
kernel.GetFileInformationByHandleEx.argtypes=[wintypes.HANDLE,wintypes.DWORD,ctypes.c_void_p,wintypes.DWORD]
def allocation(path,stat):
    if stat.st_file_attributes&(0x200|0x800):return size_on_disk(path)
    handle=kernel.CreateFileW(str(path),0,7,None,3,0,None)
    if handle==ctypes.c_void_p(-1).value:raise ctypes.WinError(ctypes.get_last_error())
    try:
        data=StandardInfo()
        if not kernel.GetFileInformationByHandleEx(handle,1,ctypes.byref(data),ctypes.sizeof(data)):
            raise ctypes.WinError(ctypes.get_last_error())
        return data.allocated
    finally:kernel.CloseHandle(handle)
def size_on_disk(path):
    hi=wintypes.DWORD()
    ctypes.set_last_error(0)
    low=size(str(path),ctypes.byref(hi))
    if low==4294967295 and ctypes.get_last_error():raise ctypes.WinError()
    return low+(hi.value<<32)
root=pathlib.Path(__file__).resolve().parents[3]
delta=pathlib.Path('D:/UniXNU-enuma-VM-20261230')
assert (root/'work/vm/build.qcow2').is_file() and (delta/'enuma-lab.qcow2').is_file()
counts=collections.Counter()
logical=collections.Counter()
actual=collections.Counter()
seen=set()
dupes=0
def abort(err):raise err
for location in (root,delta):
    for p,ds,files in os.walk(location,onerror=abort):
        ds[:]=[s for s in ds if not os.stat(os.path.join(p,s),follow_symlinks=False).st_file_attributes&1024]
        for name in files:
            path=pathlib.Path(p)/name
            rel=path.relative_to(location)
            st=path.stat(follow_symlinks=False)
            if st.st_file_attributes&1024:continue
            if (st.st_dev,st.st_ino) in seen:
                dupes+=1
                continue
            seen.add((st.st_dev,st.st_ino))
            if location==delta:group='D/overlay' if name=='enuma-lab.qcow2' else 'D/other'
            elif rel.as_posix()=='work/vm/build.qcow2':group='C/build-backing'
            elif rel.as_posix()=='work/vm/ubuntu-base.img':group='C/ubuntu-base'
            elif rel.parts[:2]==('work','vm'):group='C/tools-and-emulator'
            elif rel.parts[0].startswith('outputs'):group='C/'+rel.parts[0]
            else:group='C/sources-and-other'
            counts[group]+=1
            logical[group]+=st.st_size
            actual[group]+=allocation(path,st)
tag=datetime.datetime.now(datetime.timezone.utc)
summary=dict(utc=tag.isoformat(),allocation_api='FileStandardInfo and GetCompressedFileSizeW on sparse or compressed files',files=len(seen),hard_link_duplicates_skipped=dupes,
             groups={k:dict(files=counts[k],file_bytes=logical[k],allocated=actual[k]) for k in sorted(counts)},
             disk_C_bytes=sum(x for k,x in actual.items() if k.startswith('C/')),
             disk_D_bytes=sum(x for k,x in actual.items() if k.startswith('D/')),
             total_bytes=actual.total(),total_GiB=round(actual.total()/2**30,3),
             free_bytes={drive:shutil.disk_usage(drive+':/').free for drive in ('C','D')})
path=root/'outputs-desktop/host'/('space-'+tag.strftime('%Y%m%dT%H%M%SZ')+'.json')
with path.open('x',encoding='utf-8') as f:json.dump(summary,f,indent=2)
print(path.name)
print(json.dumps(summary,indent=2))
