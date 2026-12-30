#!/usr/bin/env python3
"""AArch64 comparison exercise for the XNU Skywalk mask loops, separate from full-kernel runs."""
from pathlib import Path
import argparse
import hashlib
import os
import subprocess

p = argparse.ArgumentParser(description=__doc__)
p.add_argument('out',type=Path)
p.add_argument('--prepare-only',action='store_true')
a = p.parse_args()
a.out.mkdir(parents=True,exist_ok=False)
home = Path.home()
arm = home/'tools/armvirt'
qemu = arm/'net-check/root/usr/bin/qemu-aarch64'
env = dict(os.environ, LD_LIBRARY_PATH=str(arm/'root/usr/lib/x86_64-linux-gnu'))
preamble = r'''
typedef unsigned char uint8_t;
typedef unsigned int uint32_t;
typedef unsigned long size_t,uintptr_t;
#define __counted_by(n)
#define __sized_by(n)
#define __arm64__ 1
#define SK_DUMP_BUF_ALIGN 16
#define SK_DUMP_BUF_SIZE 2048
#define P2ROUNDUP(a,b) ((((uintptr_t)(a))+(b)-1)&~((uintptr_t)(b)-1))
#define IS_P2ALIGNED(a,b) (((uintptr_t)(a)&((b)-1))==0)
#define NULL ((void*)0)
#define static_assert _Static_assert
#define ASSERT(b) do {if(!(b)) fail("assert",0);} while(0)
#define VERIFY(b) ASSERT(b)
#define panic_plain(msg,...) fail(msg,i)
#define kprintf(msg) emit(msg)
static char storage[2048] __attribute__((aligned(16)));
static char *sk_dump_buf=storage;
static void emit(const char *s) {
  size_t n=0;
  while(s[n]) ++n;
  register long fd asm("x0")=1;
  register const char *data asm("x1")=s;
  register long count asm("x2")=n;
  register long op asm("x8")=64;
  asm volatile("svc #0" : "+r"(fd) : "r"(data),"r"(count),"r"(op) : "memory", "cc");
}
static __attribute__((noreturn)) void done(int status) {
  register long rc asm("x0")=status;
  register long op asm("x8")=93;
  asm volatile("svc #0" :: "r"(rc),"r"(op): "memory");
  __builtin_unreachable();
}
static __attribute__((noinline,noreturn)) void fail(const char *msg,int idx) {
  emit(msg);
  char pos[]="index=000\n";
  pos[8]+=idx%10; pos[7]+=idx/10%10; pos[6]+=idx/100;
  emit(pos);
  done(1);
}
void *memset(void *ptr,int c,size_t n) {
  for (size_t i=0;i<n;++i) ((uint8_t*)ptr)[i]=(uint8_t)c;
  return ptr;
}
void *memcpy(void *dst,const void *src,size_t n) {
  for (size_t i=0;i<n;++i) ((uint8_t*)dst)[i]=((const uint8_t*)src)[i];
  return dst;
}
#define bzero(ptr,n) memset(ptr,0,n)
#define bcopy(src,dst,n) memcpy(dst,src,n)
static unsigned test_byte;
static __attribute__((noinline)) void read_frandom(void *ptr, size_t n) {
  /* Deterministic packet bytes in this freestanding test only. */
  for(size_t i=0;i<n;i++) ((uint8_t*)ptr)[i]=(test_byte+=73);
}
'''
main = '''
void _start(void) { skywalk_memcmp_mask_self_tests(); done(0); }
'''
print('Scope: standalone mask loops and ARM64 assembly. Global flow table consistency checks require XNU.')
tests=[]
headers=[]
for rid in ('r21','r22','r23'):
    tree = home/f'phase2/build-{rid}/out/enuma/macos-27.3-26C5035r/enuma_macos/tree/.cache/xnu-work/bsd'
    source = (tree/'skywalk/core/skywalk.c').read_text()
    h = (tree/'skywalk/core/skywalk_common.h').read_text()
    assembly = (tree/'dev/arm64/cpu_memcmp_mask.s').read_text()
    print(rid,'source',hashlib.sha256(source.encode()).hexdigest(),flush=True)
    h = h[h.index('static inline int\n__sk_memcmp_mask_scalar('):h.index('#endif /* KERNEL */',h.index('__sk_memcmp_mask_80B_scalar('))]
    assert 'static inline int' in h and 'sk_memcmp_mask_80B_scalar' in h
    headers.append(h)
    part = source[source.index('#define SK_MEMCMP_LEN'):source.index('/* validate flow entry mask (2-tuple) */')]
    part += source[source.index('VERIFY(sk_dump_buf != NULL);'):source.index('#define SK_COPY_LEN')]
    assert part.count('SK_MEMCMP_MASK_VERIFY(')==14 and 'SK_MEMCMP_BYTEMASK_VERIFY(byte)' in part
    assert ('optnone' in part)==(rid=='r22')
    tests.append(part)
    (a.out/(rid+'.c')).write_text(preamble+h+part+main)
    if rid=='r21':
        asm = assembly[assembly.index('#define\tsrc1'):].replace('_os_memcmp_mask_','os_memcmp_mask_')
        (a.out/'mask.S').write_text(asm)
assert tests[1].replace('/* Use a separate byte-at-a-time reference for the vector and scalar tests. */\n'
                        'static __attribute__((noinline, optnone)) int\n',
                        'static inline int\n')==tests[0]
control = '#if defined(__clang__) && __clang_major__ == 24 && defined(__arm64__)\n#pragma clang loop vectorize(disable)\n#endif\n'
assert headers[0]==headers[1]==headers[2].replace(control,'')
assert tests[0]==tests[2].replace(control,'')
assert headers[2].count(control)==tests[2].count(control)==1
print('All extracted network checks and scalar implementations identical except for the tested controls.',flush=True)
for name,cc in [('llvm24',arm/'clang-01/bin/clang'),('stock24',Path('/opt/unixnu-linux/llvm/bin/clang')),
                ('system',Path('/usr/bin/clang'))]:
    print(name,subprocess.check_output([cc,'--version'],text=True).splitlines()[0],flush=True)
    opts = [cc,'-target','aarch64-unknown-linux-gnu','-march=armv8.5-a','-ffreestanding','-fno-stack-protector',
            '-nostdlib','-static','-fuse-ld=lld','-std=gnu2x','-Werror']
    for rid,mode,flags in [('r21','optimized',['-O2']),('r21','loop',['-O2','-fno-vectorize']),
                           ('r21','slp',['-O2','-fno-slp-vectorize']),
                           ('r21','scalar',['-O2','-fno-vectorize','-fno-slp-vectorize']),
                           ('r22','optimized',['-O2']),('r22','loop',['-O2','-fno-vectorize']),
                           ('r22','slp',['-O2','-fno-slp-vectorize']),
                           ('r23','optimized',['-O2']),('r23','size',['-Os']),('r23','speed',['-O3'])]:
        exe = a.out/(rid+'-'+name+'-'+mode)
        cmd = [*opts,*flags,a.out/(rid+'.c'),a.out/'mask.S','-o',exe]
        print('Compile',exe.name,' '.join(flags),flush=True)
        subprocess.run(cmd, check=True)
        if not a.prepare_only:
            process = subprocess.run([qemu,'-cpu','cortex-a710',exe],env=env,timeout=15)
            print('RETURN',exe.name,process.returncode,flush=True)
            if (rid=='r23' or mode in ('loop','scalar') or name=='system') and process.returncode:
                raise SystemExit('Reference or final loop verification failed')
