"""Bounded host transport recovery shared by acceptance and its root helper.

Only an explicit adb offline error triggers recovery. Reboot is never resent.
The shared lock excludes our in-flight commands from server restart; /proc
also checks other same-user adb clients (including clients outside this helper).
No command output or process arguments are logged here.
"""
import contextlib
import fcntl
import os
from pathlib import Path
import re
import stat
import subprocess as sp
import time


def offline(output):
    if isinstance(output, bytes): output = output.decode(errors='replace')
    # push asks for transport features before transferring any file bytes.
    return bool(re.fullmatch(r'(?:adb: )?(?:error: )?(?:failed to get feature set: )?'
                             r'device(?: \'[^\'\r\n]+\')? offline',
                             (output or '').strip(), re.I))


def error_kind(output):
    """Fixed, nonprivate categories for the one reboot request."""
    if offline(output): return 1
    if re.search(r'closed|disconnected|connection reset|broken pipe', output, re.I): return 2
    if re.search(r'permission denied|operation not permitted|unauthorized', output, re.I): return 3
    if re.search(r'no devices|device .*not found', output, re.I): return 4
    return 0


def other_adb_client(adb):
    """Conservatively refuse restart if a same-user adb client may be active.

    Check only executable/script positions, never search shell payloads. The
    long-lived adb server itself is expected and is excluded by its server argv.
    Unreadable same-user process state refuses restart.
    """
    names = {'adb', Path(adb).name}
    try:
        for process in Path('/proc').iterdir():
            if not process.name.isdigit() or int(process.name) == os.getpid(): continue
            try:
                if process.stat().st_uid != os.getuid(): continue
                args = process.joinpath('cmdline').read_bytes().split(b'\0')
                args = [a.decode(errors='replace') for a in args if a]
                if not args: continue  # zombie/kernel task
                index = 0 if Path(args[0]).name in names else 1
                if index >= len(args) or Path(args[index]).name not in names: continue
                command = args[index+1:]
                if command[:1] == ['-L'] and len(command) >= 2:
                    command = command[2:]
                if command[:2] == ['fork-server', 'server'] or command[:1] == ['server']:
                    continue
                return True
            except FileNotFoundError:
                continue  # process exited during the scan
            except (OSError, ValueError):
                return True
    except OSError:
        return True
    return False


class Host:
    def __init__(self, adb):
        self.adb = str(adb)
        self.evidence = dict(offline=0, reconnects=0, server_restarts=0,
                             restart_busy=0, restart_limited=0, recovered=0)

    @contextlib.contextmanager
    def lock(self, end, exclusive=False):
        # close_fds in subprocess.run prevents a newly spawned server inheriting
        # this fd. All same-user instances share this lock across worktrees.
        path = Path(os.environ.get('XDG_RUNTIME_DIR', '/tmp'))/f'a9-adb-host-{os.getuid()}.lock'
        fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        try:
            info = os.fstat(fd)
            if info.st_uid != os.getuid() or not stat.S_ISREG(info.st_mode):
                raise OSError('invalid host adb lock')
            mode = fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH
            acquired = False
            while time.monotonic() < end:
                try:
                    fcntl.flock(fd, mode | fcntl.LOCK_NB)
                    acquired = True
                    break
                except BlockingIOError:
                    if exclusive: break
                    time.sleep(min(.01, max(0, end-time.monotonic())))
            yield fd if acquired else None
        finally:
            os.close(fd)

    def _control(self, args, end, env):
        left = end-time.monotonic()
        if left <= 0: return None
        try:
            return sp.run([self.adb, *args], stdin=sp.DEVNULL, stdout=sp.PIPE,
                          stderr=sp.STDOUT, timeout=min(3, left), env=env,
                          close_fds=True)
        except (OSError, sp.TimeoutExpired):
            return None

    def recover(self, end, env=None):
        # The initiating adb client has already exited before taking LOCK_EX.
        with self.lock(end, exclusive=True) as acquired:
            if not acquired:
                self.evidence['restart_busy'] += 1
                return False
            self.evidence['offline'] += 1
            self.evidence['reconnects'] += 1
            self._control(['reconnect', 'offline'], end, env)
            state = self._control(['get-state'], end, env)
            if state and state.returncode == 0 and state.stdout.strip() == b'device':
                os.ftruncate(acquired, 0)
                self.evidence['recovered'] += 1
                return True
            # Do not restart on absent/unauthorized/unknown transport. Require
            # positive persistent offline evidence and no other active client.
            if not state or not (state.stdout.strip() == b'offline' or offline(state.stdout)):
                return False
            if other_adb_client(self.adb):
                self.evidence['restart_busy'] += 1
                return False
            # A persistent outage can spawn many onb-root processes. Share the
            # one-restart allowance until an adb operation succeeds again.
            if os.fstat(acquired).st_size:
                self.evidence['restart_limited'] += 1
                return False
            os.write(acquired, b'restart_attempted\n')
            self.evidence['server_restarts'] += 1
            self._control(['kill-server'], end, env)
            self._control(['start-server'], end, env)
            state = self._control(['get-state'], end, env)
            ready = bool(state and state.returncode == 0 and state.stdout.strip() == b'device')
            self.evidence['recovered'] += int(ready)
            if ready: os.ftruncate(acquired, 0)
            return ready

    def run(self, argv, *, timeout, retry_offline=True, **kwargs):
        end = time.monotonic()+timeout
        requested_stderr = kwargs.pop('stderr', None)
        # Inspect adb's stderr even when the caller suppresses it. Preserve the
        # caller's stdout/stderr contract after classifying the transport error.
        kwargs['stderr'] = sp.STDOUT if requested_stderr == sp.STDOUT else sp.PIPE
        def attempt():
            with self.lock(end) as acquired:
                if not acquired: raise sp.TimeoutExpired(argv, timeout)
                return sp.run(argv, timeout=max(.001, end-time.monotonic()),
                              close_fds=True, **kwargs)
        def is_offline(result):
            output = result.stdout or ('' if kwargs.get('text') else b'')
            if result.stderr: output += result.stderr
            return (result.returncode != 0 and offline(output)) or (
                list(argv)[1:] == ['get-state'] and output.strip() in ('offline', b'offline'))
        result = attempt()
        if is_offline(result):
            ready = self.recover(end, kwargs.get('env'))
            # An explicit offline response means no remote command was sent.
            # Never replay reboot even then; its request rc remains evidence.
            if ready and retry_offline and list(argv)[1:2] != ['reboot']:
                result = attempt()
        if result.returncode == 0 and not is_offline(result):
            with self.lock(end, exclusive=True) as acquired:
                if acquired: os.ftruncate(acquired, 0)
        if requested_stderr == sp.DEVNULL: result.stderr = None
        return result
