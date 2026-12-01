// SPDX-License-Identifier: GPL-2.0-only
/* Trial ramdisk only: request the existing kernel deadline cancellation from
 * the real sys.boot_completed property. No userspace reset or deadline pet. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <signal.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/stat.h>
#include <sys/sysmacros.h>
#include <sys/wait.h>
#include <sched.h>
#include <time.h>
#include <unistd.h>

#ifndef TRIAL_NODE
#define TRIAL_NODE "/sys/module/a9_boot_deadline/parameters/boot_completed"
#endif
#ifndef TRIAL_GETPROP
#define TRIAL_GETPROP "/system/bin/getprop"
#endif
#ifndef TRIAL_ROOT
#define TRIAL_ROOT "/proc/1/root"
#endif

static int kmsg=-1, attr=-1;

static void adopt(void)
{
    char context[128]={0};
    if (attr<0) return;
    lseek(attr,0,SEEK_SET);
    if (read(attr,context,sizeof(context)-1)<=0) return;
    if (!strcmp(context,"kernel")) {
        lseek(attr,0,SEEK_SET);
        if (write(attr,"kernel",6)>0) {
            close(attr);attr=open("/proc/self/attr/current",O_RDWR|O_CLOEXEC);
        }
    } else if (!strncmp(context,"u:r:kernel:",11)) {
        const char *next="u:r:a9ml_rootsh:s0";
        lseek(attr,0,SEEK_SET);
        if (write(attr,next,strlen(next))>0) {close(attr);attr=-1;}
    }
}

/* Each query is bounded even if Android's linker or property service stalls.
 * The child changes its own root only; the monitor keeps its private sysfs. */
static bool boot_completed(void)
{
    static pid_t outstanding=-1;
    if (outstanding>0) {
        if (waitpid(outstanding,NULL,WNOHANG)!=outstanding) return false;
        outstanding=-1;
    }
    int pipefd[2];
    if (pipe2(pipefd,O_CLOEXEC|O_NONBLOCK)) return false;
    pid_t pid=fork();
    if (!pid) {
        close(pipefd[0]);
        if (dup2(pipefd[1],STDOUT_FILENO)<0) _exit(126);
        close(pipefd[1]);close(STDERR_FILENO);
        if (chroot(TRIAL_ROOT) || chdir("/")) _exit(126);
        execl(TRIAL_GETPROP,"getprop","sys.boot_completed",NULL);
        _exit(127);
    }
    close(pipefd[1]);
    if (pid<0) {close(pipefd[0]);return false;}
    struct pollfd p={.fd=pipefd[0],.events=POLLIN};
    char value[16]={0};
    int count=poll(&p,1,1000)>0 ? (int)read(pipefd[0],value,sizeof(value)-1) : -1;
    close(pipefd[0]);
    int status=0;
    if (waitpid(pid,&status,WNOHANG)!=pid) {
        kill(pid,SIGKILL);
        if (waitpid(pid,&status,WNOHANG)!=pid) outstanding=pid;
    }
    /* getprop has one tiny write; require the complete canonical value. */
    return count==2 && !memcmp(value,"1\n",2);
}

static int node_value(void)
{
    char value[8]={0};int f=open(TRIAL_NODE,O_RDONLY|O_CLOEXEC);
    if (f<0) return -1;
    int n=(int)read(f,value,sizeof(value)-1);close(f);
    return n>0 && value[0]=='1' ? 1 : 0;
}

static bool request_cancel(void)
{
    int f=open(TRIAL_NODE,O_WRONLY|O_CLOEXEC);
    if (f<0) return false;
    bool ok=write(f,"1",1)==1;int saved=errno;close(f);errno=saved;
    return ok;
}

#ifndef TRIAL_TEST
int main(void)
{
    /* Mirror the proven pre-policy logger's namespace and identity setup.
     * This worker does not depend on the logger or kdebuginfo being usable. */
    if (unshare(CLONE_NEWNS) || mount(NULL,"/",NULL,MS_REC|MS_PRIVATE,NULL)) return 1;
    if ((mkdir("/a9-trial",0700) && errno!=EEXIST) ||
        mount("tmpfs","/a9-trial","tmpfs",MS_NOSUID,"mode=0700,size=64k") ||
        chdir("/a9-trial") || chroot(".")) return 1;
    mkdir("/proc",0700);mkdir("/sys",0700);
    if (mount("proc","/proc","proc",MS_NOSUID|MS_NODEV|MS_NOEXEC,NULL) ||
        mount("sysfs","/sys","sysfs",MS_NOSUID|MS_NODEV|MS_NOEXEC,NULL)) return 1;
    attr=open("/proc/self/attr/current",O_RDWR|O_CLOEXEC);
    adopt(); /* Adopt SID_KERNEL before opening descriptors that survive load. */
    mknod("/kmsg",S_IFCHR|0600,makedev(1,11));
    kmsg=open("/kmsg",O_WRONLY|O_NONBLOCK|O_CLOEXEC);
    dprintf(kmsg,"<5>A9_TRIAL_COMPLETE watching sys.boot_completed; no timer pets\n");
    bool requested=false;
    for (;;) {
        struct timespec now;
        if (clock_gettime(CLOCK_BOOTTIME,&now) || now.tv_sec>=300) return 1;
        adopt();
        if (!requested && boot_completed()) {
            if (request_cancel()) {
                requested=true;
                dprintf(kmsg,"<5>A9_TRIAL_COMPLETE sys.boot_completed=1 cancel requested\n");
            }
        }
        if (requested && node_value()==1) {
            dprintf(kmsg,"<5>A9_TRIAL_COMPLETE kernel deadline disarmed\n");
            return 0;
        }
        poll(NULL,0,1000);
    }
}
#endif
