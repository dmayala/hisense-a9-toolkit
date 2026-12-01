// SPDX-License-Identifier: MIT
/* Daily companion lifetime owner. No syscall tracing or diagnostic files.
 * Keep the kernel's EXITKILL relationship used by the trial launcher: unlike
 * PDEATHSIG it survives the sandbox's UID/GID changes. After one startup stop,
 * the child runs freely until exit or a real signal; no PTRACE_SYSCALL requests.
 */
#define _GNU_SOURCE
#include <sys/ptrace.h>
#include <sys/prctl.h>
#include <sys/types.h>
#include <sys/wait.h>
#include <errno.h>
#include <signal.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>

static pid_t join(pid_t child, int *status)
{
    pid_t result;
    do { result = waitpid(child, status, 0); } while (result < 0 && errno == EINTR);
    return result;
}

int main(int argc, char **argv)
{
#ifndef A9_LIFETIME_TEST
    if (argc != 2 || (strcmp(argv[1], "rmtfs") && strcmp(argv[1], "tqftpserv") &&
        strcmp(argv[1], "pd-mapper") && strcmp(argv[1], "diag-router"))) return 2;
#else
    if (argc < 2) return 2;
#endif
    pid_t parent = getpid();
    pid_t child = fork();
    if (child < 0) return 125;
    if (!child) {
        /* Cover death before the parent installs EXITKILL. Sandbox credential
         * changes clear PDEATHSIG later, when EXITKILL already owns lifetime. */
        if (prctl(PR_SET_PDEATHSIG, SIGKILL) || getppid() != parent) _exit(126);
        if (ptrace(PTRACE_TRACEME, 0, NULL, NULL) || raise(SIGSTOP)) _exit(126);
#ifndef A9_LIFETIME_TEST
        execl("/vendor/bin/a9-wifi-sandbox", "a9-wifi-sandbox", argv[1], NULL);
#else
        execv(argv[1], argv + 1);
#endif
        _exit(127);
    }
    int status;
    if (join(child, &status) != child || !WIFSTOPPED(status) || WSTOPSIG(status) != SIGSTOP ||
        ptrace(PTRACE_SETOPTIONS, child, NULL,
               (void *)(long)(PTRACE_O_EXITKILL | PTRACE_O_TRACEEXEC))) goto fail;
    int signal = 0;
    for (;;) {
        if (ptrace(PTRACE_CONT, child, NULL, (void *)(long)signal) ||
            join(child, &status) != child) goto fail;
        if (WIFEXITED(status)) return WEXITSTATUS(status);
        if (WIFSIGNALED(status)) return 128 + WTERMSIG(status);
        if (!WIFSTOPPED(status)) goto fail;
        /* Suppress only our exec notification; deliver actual daemon signals. */
        signal = (unsigned int)status >> 16 == PTRACE_EVENT_EXEC ? 0 : WSTOPSIG(status);
    }
fail:
    kill(child, SIGKILL);
    (void)join(child, &status);
    return 125;
}
