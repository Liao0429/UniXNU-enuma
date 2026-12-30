// SPDX-License-Identifier: MIT
// UniXNU macOS owner layout. Its kernel mounts the volumes and creates the
// VM and Hardware firmlinks before PID 1 runs. Both mount phases must verify
// those actual mount points; no role volume belongs to the immutable OS disk.
typedef unsigned int U32;
typedef unsigned long long U64;
// Darwin arm64 statfs, and the fixed prefix of stat. The remainder is opaque.
struct fsinfo {
    U32 blocksize, iosize;
    U64 blocks, free, available, files, freefiles;
    U32 fsid[2], owner, type, flags, subtype;
    char kind[16], point[1024], from[1024];
    U32 more_flags, reserved[7];
};
struct fileinfo {
    U32 device;
    unsigned short mode, links;
    U64 ino;
    unsigned char tail[256];
};
_Static_assert(sizeof(struct fsinfo)==2168 && __builtin_offsetof(struct fsinfo,flags)==64,"Darwin statfs ABI");
_Static_assert(__builtin_offsetof(struct fileinfo,ino)==8,"Darwin stat ABI");
extern int statfs(const char *,struct fsinfo *);
extern int stat(const char *,struct fileinfo *);
extern int access(const char *,int);
extern long write(int,const void *,unsigned long);
#define NOTE(text) ((void)write(2,"Enuma volumes: " text "\n",sizeof("Enuma volumes: " text "\n")-1))
static int apfs(const struct fsinfo *volume) {
    const char *p=volume->kind;
    return p[0]=='a' && p[1]=='p' && p[2]=='f' && p[3]=='s' && p[4]==0 && volume->blocksize!=0 && volume->blocks!=0;
}
static int mapping(const char *role,const char *backing,const struct fsinfo *data) {
    struct fileinfo a,b;
    struct fsinfo fs;
    if (stat(role,&a) || stat(backing,&b) || statfs(role,&fs)) return 0;
    return (a.mode&0170000)==0040000 && a.device==b.device && a.ino==b.ino &&
           apfs(&fs) && !(fs.flags&1) && fs.fsid[0]==data->fsid[0] && fs.fsid[1]==data->fsid[1] &&
           !access(role,3);
}
int main(int argc,char **argv) {
    if (argc!=2 || !argv[1] || (argv[1][0]!='1' && argv[1][0]!='2') || argv[1][1]) {
        NOTE("unsupported phase");return 64;
    }
    struct fsinfo system,data;
    if (statfs("/",&system) || !apfs(&system) || !(system.flags&1)) {
        NOTE("read-only APFS root not mounted");return 65;
    }
    if (statfs("/System/Volumes/Data",&data) || !apfs(&data) || (data.flags&1) || !data.available ||
        (system.fsid[0]==data.fsid[0] && system.fsid[1]==data.fsid[1])) {
        NOTE("missing or unwritable APFS Data");return 66;
    }
    if (!mapping("/System/Volumes/VM","/private/var/vm",&data)) {
        NOTE("VM is not backed by writable Data");return 67;
    }
    if (!mapping("/System/Volumes/Hardware","/private/var/db/hardware-volume",&data)) {
        NOTE("Hardware is not backed by writable Data");return 68;
    }
    if (access("/System/Cryptexes/OS/System/Library/Frameworks/JavaScriptCore.framework/Versions/A/Resources/Info.plist",4)) {
        NOTE("SystemOS view unavailable");return 69;
    }
    if (access("/Applications/Safari.app/Contents/Info.plist",4)) {
        NOTE("App view unavailable");return 70;
    }
    if (argv[1][0]=='1') NOTE("phase 1 verified read-only OS, Data, VM, Hardware and both cryptex views");
    else NOTE("phase 2 verified read-only OS, Data, VM, Hardware and both cryptex views");
    return 0;
}
