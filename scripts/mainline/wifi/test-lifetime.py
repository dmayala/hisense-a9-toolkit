#!/usr/bin/env python3
"""Real host ptrace/EXITKILL checks against owned synthetic children only."""
import ctypes
import os
from pathlib import Path
import signal
import shutil
import subprocess as sp
import tempfile
import time

HERE = Path(__file__).resolve().parent


def running(binary):
    sleep = shutil.which('sleep')
    parent = sp.Popen([str(binary), sleep, '30'])
    try:
        until = time.monotonic() + 5
        while time.monotonic() < until:
            children = Path(f'/proc/{parent.pid}/task/{parent.pid}/children').read_text().split()
            if children:
                child = int(children[0])
                if os.readlink(f'/proc/{child}/exe') == os.path.realpath(sleep):
                    return parent, child
            time.sleep(.01)
        raise AssertionError('lifetime child did not exec')
    except BaseException:
        parent.kill(); parent.wait()
        raise


def main():
    # Reap our deliberately orphaned child; never leave it for host PID1.
    assert ctypes.CDLL(None).prctl(36, 1, 0, 0, 0) == 0  # PR_SET_CHILD_SUBREAPER
    with tempfile.TemporaryDirectory(prefix='a9-lifetime-') as temporary:
        binary = Path(temporary)/'lifetime'
        sp.run([os.environ.get('CC', 'cc'), '-std=c11', '-O2', '-Wall', '-Wextra', '-Werror',
                '-DA9_LIFETIME_TEST', str(HERE/'lifetime.c'), '-o', str(binary)], check=True)
        assert sp.run([binary, '/bin/sh', '-c', 'exit 23'], timeout=5).returncode == 23
        assert sp.run([binary, '/nonexistent-a9-test-command'], timeout=5).returncode == 127
        print('PASS normal child status and exec failure')
        parent, child = running(binary)
        try:
            os.kill(child, signal.SIGTERM)
            assert parent.wait(timeout=5) == 128 + signal.SIGTERM
        finally:
            if parent.poll() is None: parent.kill(); parent.wait()
        print('PASS actual child signal delivered and status preserved')
        parent, child = running(binary)
        try:
            parent.kill(); parent.wait(timeout=5)
            until = time.monotonic() + 5
            while time.monotonic() < until:
                done, status = os.waitpid(child, os.WNOHANG)
                if done:
                    assert os.WIFSIGNALED(status) and os.WTERMSIG(status) == signal.SIGKILL
                    break
                time.sleep(.01)
            else: raise AssertionError('EXITKILL did not remove child')
        finally:
            try: os.kill(child, signal.SIGKILL); os.waitpid(child, 0)
            except ProcessLookupError: pass
            except ChildProcessError: pass
        print('PASS unexpected lifetime-owner death kills and reaps the child')


if __name__ == '__main__':
    main()
