// Linux-hosted unit tests. The executable for the lab guest compiles volume-check.c alone.
#define statfs fakefs
#define stat fakeinfo
#define access fakeaccess
#define main check
#include "volume-check.c"
#undef main
#include <string.h>
#include <assert.h>
#include <stdio.h>
static int failure;
int fakefs(const char *path,struct fsinfo *out) {
    int root=!strcmp(path,"/");
    *out=(struct fsinfo){.blocksize=4096,.blocks=4096,.available=38,.fsid={root?1:2,0},.flags=root,.kind="apfs"};
    if (failure==65 && root) out->flags=0;
    if (failure==66 && !root) out->flags=1;
    if (failure==71 && !root) out->fsid[0]=1;
    if (failure==72 && !root) out->available=0;
    return 0;
}
int fakeinfo(const char *path,struct fileinfo *st) {
    *st=(struct fileinfo){.device=5,.mode=0040755,.ino=26};
    if (failure==67 && !strcmp(path,"/System/Volumes/VM")) st->ino=32;
    if (failure==68 && !strcmp(path,"/System/Volumes/Hardware")) return -1;
    if (failure==73) st->mode=0100644;
    return 0;
}
int fakeaccess(const char *path,int mode) {
    if (failure==69 && strstr(path,"JavaScriptCore")) return -1;
    if (failure==70 && strstr(path,"Safari.app")) return -1;
    return mode==3 && failure==74 ? -1:0;
}
int main(void) {
    char *args[]={"apfs_boot_util","1",0};
    assert(check(1,args)==64);
    assert(check(2,args)==0);
    args[1]="2";
    assert(check(2,args)==0);
    args[1]="01";
    assert(check(2,args)==64);
    args[1]="1";
    for(failure=65;failure<=70;failure++) assert(check(2,args)==failure);
    for(failure=71;failure<=72;failure++) assert(check(2,args)==66);
    for(failure=73;failure<=74;failure++) assert(check(2,args)==67);
    puts("PASS: 2 verified phases, 12 invalid invocations and layout errors rejected (test fixtures only)");
}
