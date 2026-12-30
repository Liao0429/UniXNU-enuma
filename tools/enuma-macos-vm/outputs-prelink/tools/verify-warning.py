"""Verify one redacted finding using the unmodified public compiler inputs."""
import functools
import hashlib
import itertools
import json
from pathlib import Path

def check(root):
    target=root/'evidence/scan-index'
    f=target/'prelink-large-01-scan.json'
    [alert]=json.loads(f.read_text())
    assert alert['RuleID']=='generic-api-key' and alert['StartLine']==alert['EndLine']==11147
    line=next(itertools.islice((target/'prelink-large-01.log').open(),11146,None))
    assert hashlib.sha256(line.encode()).hexdigest()=='fd713298febc88813f2de7be99a0f9aca77ac2e5652aac699f222d1306a5ef37'
    text=''.join(line.split())
    [hdr]=(root/'phase2/build-r16').glob('out/enuma/*/enuma_macos/tree/build/xnu/fileset-reference/*/snapshot-obj/EXPORT_HDRS')
    path1='osfmk/arm/machine_routines.h'
    path2='security/security/mac_internal.h'
    code=(hdr/path1).read_text().splitlines()[1403]
    macro=(hdr/path2).read_text().splitlines()[265]
    a=''.join(code[code.index('d *ptr,'):].split())
    b='266|'+''.join(macro.rstrip().removesuffix('\\').split())
    @functools.lru_cache(None)
    def interleave(i,j):
        n=i+j
        if n==len(text):return i==len(a) and j==len(b)
        return ((i<len(a) and text[n]==a[i] and interleave(i+1,j)) or
                (j<len(b) and text[n]==b[j] and interleave(i,j+1)))
    assert a=='d*ptr,ptrauth_keykey,uint64_tmodifier)' and b=='266|MAC_POLICY_ITERATE({'
    assert interleave(0,0)
    return dict(rule='generic-api-key', file='r16 snapshot-build.log',index_line=11147,
        fragments=[path1+':1404',path2+':266'],verdict='All non-whitespace characters are an exact interleaving of the two public diagnostics. No credentials.',
        sha256=hashlib.sha256(line.encode()).hexdigest())

if __name__=='__main__':
    assert __debug__
    print(json.dumps(check(Path.home()),indent=2))
