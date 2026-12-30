/* Install the verified newc template on a new, empty APFS filesystem in the
 * isolated TCG writer. Absolute link targets are data, never extract through links. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/openat2.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <sys/types.h>
#include <sys/xattr.h>
#include <unistd.h>

static const struct attr {const char *name; const unsigned char *data; size_t length;} attrs[] = {
#include "template-attrs.inc"
};
static char path[4096];
static void fail(const char *why) {
    fprintf(stderr, "template writer %s %s: %s\n",why,path,strerror(errno));
    exit(1);
}
static void read_exact(FILE *f,void *ptr,size_t length) {
    if (fread(ptr,1,length,f)!=length) fail("read");
}
static unsigned field(const char *raw) {
    unsigned v=0;
    for (unsigned i=0;i<8;i++) {
        unsigned c=raw[i];
        if (c>='0' && c<='9') c-='0';
        else if (c>='A' && c<='F') c=c-'A'+10;
        else fail("invalid hex");
        v=(v<<4)|c;
    }
    return v;
}
static int open_dir(int dir,const char *rel) {
    struct open_how how={.flags=O_DIRECTORY|O_NOFOLLOW|O_RDONLY|O_CLOEXEC,
                         .resolve=RESOLVE_NO_SYMLINKS|RESOLVE_BENEATH};
    int d=syscall(SYS_openat2,dir,rel,&how,sizeof(how));
    if(d<0) fail("open directory");
    return d;
}
int main(int argc,char **argv) {
    if(argc!=2 || strcmp(argv[1],"/dev/vdb") || geteuid()!=0) return 2;
    char here[128];
    if(!getcwd(here,sizeof(here)) || strcmp(here,"/new")) return 2;
    FILE *f=fopen(argv[1],"rb");
    if(!f) fail("input");
    int root=open(".",O_DIRECTORY|O_RDONLY);
    if(root<0) fail("root");
    umask(0);
    unsigned entries=0,files=0,dirs=0,links=0,applied=0;
    for(;;) {
        char raw[110],pad[3];
        read_exact(f,raw,sizeof(raw));
        if(memcmp(raw,"070701",6)) fail("header");
        unsigned mode=field(raw+14),uid=field(raw+22),gid=field(raw+30);
        unsigned mtime=field(raw+46),len=field(raw+54),size=field(raw+94);
        if (size<2 || size>sizeof(path) || len>64*1024*1024) fail("size");
        read_exact(f,path,size);
        if(path[size-1] || strlen(path)!=size-1 || path[0]=='/') fail("path");
        read_exact(f,pad,(-(sizeof(raw)+size))&3);
        if(!strcmp(path,"TRAILER!!!")) break;
        char parent[sizeof(path)];
        memcpy(parent,path,size);
        char *base=strrchr(parent,'/');
        int dir;
        if (base) {*base++=0;dir=open_dir(root,parent);}
        else {dir=dup(root);base=parent;}
        if(dir<0 || !*base || !strcmp(base,".") || !strcmp(base,"..")) fail("component");
        if(S_ISDIR(mode)) {
            if(len || mkdirat(dir,base,0700)) fail("mkdir");
            dirs++;
        } else if(S_ISREG(mode)) {
            int fd=openat(dir,base,O_WRONLY|O_CREAT|O_EXCL|O_NOFOLLOW,0600);
            if(fd<0) fail("open");
            char buf[65536];
            for(unsigned left=len;left;) {
                unsigned n=left>sizeof(buf)?sizeof(buf):left;
                read_exact(f,buf,n);
                for(unsigned done=0;done<n;) {
                    ssize_t r=write(fd,buf+done,n-done);
                    if(r<=0) fail("write");
                    done+=r;
                }
                left-=n;
            }
            if(close(fd)) fail("close");
            files++;
        } else if(S_ISLNK(mode)) {
            char target[4096];
            if(!len || len>=sizeof(target)) fail("link size");
            read_exact(f,target,len);
            target[len]=0;
            mode_t previous_mask=umask((~mode)&0777);
            if(strlen(target)!=len || symlinkat(target,dir,base)) fail("link");
            umask(previous_mask);
            links++;
        } else fail("unknown type");
        read_exact(f,pad,(-len)&3);
        struct stat st;
        if(fstatat(dir,base,&st,AT_SYMLINK_NOFOLLOW)) fail("stat");
        if ((st.st_uid!=uid || st.st_gid!=gid) && fchownat(dir,base,uid,gid,AT_SYMLINK_NOFOLLOW)) fail("owner");
        if(!S_ISLNK(mode)) {
            if(fchmodat(dir,base,mode&07777,0)) fail("mode");
            struct timespec times[2]={{.tv_sec=mtime},{.tv_sec=mtime}};
            if(utimensat(dir,base,times,AT_SYMLINK_NOFOLLOW)) fail("times");
        }
        for(unsigned j=0;j<sizeof(attrs)/sizeof(*attrs);j++) if(!strcmp(path,attrs[j].name)) {
            if(lsetxattr(path,"osx.com.apple.rootless",attrs[j].data,attrs[j].length,XATTR_CREATE)) fail("xattr");
            applied++;
        }
        close(dir);
        if(++entries%1000==0) {printf("installed %u\n",entries);fflush(stdout);}
    }
    if(applied!=sizeof(attrs)/sizeof(*attrs)) fail("xattr count");
    printf("Installed %u entries = %u files + %u dirs + %u links, %u original xattrs\n",entries,files,dirs,links,applied);
    close(root);
    return fclose(f);
}
