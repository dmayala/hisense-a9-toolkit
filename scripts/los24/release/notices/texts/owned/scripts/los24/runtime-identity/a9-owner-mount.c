// SPDX-License-Identifier: MIT
// Fixed owner-RAM publication; no partition opens or writes. Toybox's -o bind
// remount inference can remount the backing filesystem; pass MS_BIND explicitly.
#define _GNU_SOURCE
#include <sys/mount.h>
#include <sys/stat.h>
#include <sys/statvfs.h>
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

static const char *const sources[]={
 "/mnt/vendor/a9-identity/wifi/seeds",
 "/mnt/vendor/a9-identity/wifi/assets.sha256",
 "/mnt/vendor/a9-identity/bluetooth/address"};
static const char *const targets[]={
 "/vendor/etc/a9-wifi/seeds", "/vendor/etc/a9-wifi/assets.sha256",
 "/vendor/etc/bluetooth/local-bd-address"};
static int (*mount_call)(const char *,const char *,const char *,unsigned long,const void *)=mount;
static int (*umount_call)(const char *)=umount;

static int publish(const char *src,const char *dst,int existing) {
 if (!existing && mount_call(src,dst,NULL,MS_BIND,NULL)) return errno?errno:1;
 // This changes ONLY this bind's VFS flags, never the tmpfs superblock/source.
 if (mount_call(NULL,dst,NULL,MS_BIND|MS_REMOUNT|MS_RDONLY|MS_NOSUID|MS_NODEV|MS_NOEXEC,NULL)) {
  int saved=errno?errno:1;
  if (!existing) umount_call(dst);
  return saved;
 }
 return 0;
}
static int is_mounted(const char *target) {
 FILE *f=fopen("/proc/self/mountinfo","re");
 if (!f) return -1;
 char *line=NULL,path[4096];size_t cap=0;int found=0;
 while (getline(&line,&cap,f)>=0) {
  // Fixed paths contain no whitespace/escape sequences.
  if (sscanf(line,"%*u %*u %*s %*s %4095s",path)==1 && !strcmp(path,target)) found++;
 }
 int bad=ferror(f);free(line);fclose(f);return bad?-1:found;
}
static int same_object(const char *src,const char *dst) {
 struct stat a,b;
 return !stat(src,&a) && !stat(dst,&b) && a.st_dev==b.st_dev && a.st_ino==b.st_ino;
}
// Native self-test records calls; no real mounts, privilege or partition reads.
static unsigned long observed[2];static int calls,unmounts,fail_at;
static int fake_mount(const char *s,const char *d,const char *t,unsigned long flags,const void *o) {
 (void)d;(void)t;(void)o;
 if (calls>=2 || (calls==0 && !s) || (calls==1 && s)) return -1;
 observed[calls++]=flags;if(calls==fail_at) {errno=EACCES;return -1;}return 0;
}
static int fake_umount(const char *d) {(void)d;unmounts++;return 0;}
static int selftest(void) {
 mount_call=fake_mount;umount_call=fake_umount;
 for (int fail=0;fail<=2;fail++) {
  calls=unmounts=0;fail_at=fail;
  int rc=publish("fixture-source","fixture-target",0);
  if ((rc!=0)!=(fail!=0) || observed[0]!=MS_BIND) return 1;
  if (fail!=1 && observed[1]!=(MS_BIND|MS_REMOUNT|MS_RDONLY|MS_NOSUID|MS_NODEV|MS_NOEXEC)) return 1;
  if (unmounts!=(fail==2)) return 1;
 }
 return 0;
}
int main(int argc,char **argv) {
 if (argc==2 && !strcmp(argv[1],"--self-test")) return selftest();
 if (getuid()!=0) return 1;
 if (argc==3 && !strcmp(argv[1],"release-persist")) {
  int valid=0;
  for (unsigned i=0;i<3;i++) {
   const char *roles[]={"wifi","sensors","bluetooth"};char p[128];
   snprintf(p,sizeof(p),"/mnt/vendor/a9-identity/%s/persist",roles[i]);
   if (!strcmp(p,argv[2])) valid=1;
  }
  if (!valid) return 2;
  int n=is_mounted(argv[2]);if (n==0) return 0;if (n!=1) return 1;
  struct stat dev,point;struct statvfs fs;
  if (stat("/dev/block/by-name/persist",&dev) || !S_ISBLK(dev.st_mode) ||
      stat(argv[2],&point) || point.st_dev!=dev.st_rdev ||
      statvfs(argv[2],&fs) || !(fs.f_flag&ST_RDONLY)) return 1;
  return umount(argv[2])?1:0;
 }
 if (argc!=4) return 2;
 int valid=0;
 for (unsigned i=0;i<3;i++) if (!strcmp(argv[2],sources[i]) && !strcmp(argv[3],targets[i])) valid=1;
 if (!valid) return 2;
 int n=is_mounted(argv[3]);if (n<0 || n>1) return 1;
 if (!strcmp(argv[1],"unbind")) {
  if (!n) return 0;
  if (!same_object(argv[2],argv[3])) return 1;
  return umount(argv[3])?1:0;
 }
 if (strcmp(argv[1],"bind-ro")) return 2;
 if (n && !same_object(argv[2],argv[3])) return 1;
 int rc=publish(argv[2],argv[3],n);if (rc) return rc;
 struct statvfs fs;
 return !same_object(argv[2],argv[3]) || statvfs(argv[3],&fs) || !(fs.f_flag&ST_RDONLY);
}
