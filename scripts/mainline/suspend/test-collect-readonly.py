#!/usr/bin/env python3
"""Focused snapshot/availability/privacy tests; fixtures only, including Android shell/awk."""
from pathlib import Path
import hashlib
import json
import os
import subprocess as sp
import tempfile

HERE = Path(__file__).resolve().parent
QEMU = Path("/nix/store/abpmwxx8hzfv201mjri0bxmg4jsf4gw9-qemu-10.1.0/bin/qemu-aarch64")
ANDROID = Path("/home/user/A9-build/mainline/sol-wifi/target-audit")
SCRIPT = HERE / "collect-readonly.sh"

def main():
    with tempfile.TemporaryDirectory(prefix="suspend-readonly-") as temp:
        root = Path(temp)
        fs, commands = root/"fs", root/"commands"
        commands.mkdir()
        def put(path, data):
            p = fs/path.lstrip("/")
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(data)
        def command(name, text):
            p = commands/name
            p.write_text("#!/bin/sh\n"+text)
            p.chmod(0o755)
        command("getprop", "echo running\n")
        command("dumpsys", """cat <<'DATA'
POWER MANAGER (dumpsys power)
  mWakefulness=Asleep
  mHoldingWakeLockSuspendBlocker=true
  mHoldingDisplaySuspendBlocker=false
Wake Locks: size=3
  PARTIAL_WAKE_LOCK 'WifiSuspend' DISABLED ACQ=-1h (uid=PRIVATE_UID pid=PRIVATE_PID)
  PARTIAL_WAKE_LOCK 'PRIVATE_TAG' WorkSource{PRIVATE_ACCOUNT PRIVATE_NETWORK}
  PARTIAL_WAKE_LOCK "AudioMix" package=PRIVATE_PACKAGE
Suspend Blockers: size=2
  PowerManagerService.WakeLocks: ref count=1
  PowerManagerService.Display: ref count=0
DATA
""")
        header="name active_count event_count wakeup_count expire_count active_since total_time max_time last_change prevent_suspend_time\n"
        put("/sys/kernel/debug/wakeup_sources", header+"a9ml_test_awake 1 2 0 0 4000 4000 4000 10 0\nPRIVATE_NETWORK 7 8 9 0 25 26 27 28 0\n")
        put("/d/wakeup_sources", "")
        put("/sys/power/wake_lock", "a9ml_test_awake PRIVATE_TAG\n")
        put("/sys/power/suspend_stats/success", "13\n")
        put("/sys/power/suspend_stats/fail", "2\n")
        put("/sys/power/suspend_stats/last_failed_dev", "phy0\n")
        put("/sys/power/suspend_stats/last_failed_errno", "-16\n")
        put("/sys/power/suspend_stats/last_failed_step", "suspend\n")
        put("/sys/power/mem_sleep", "[s2idle]\n")
        put("/sys/module/qcom_wdt/parameters/a9_guard", "N\n")
        put("/sys/module/cpuidle/parameters/off", "1\n")
        put("/sys/class/wakeup/wakeup0/name", "android0\n")
        fields="active_count event_count wakeup_count expire_count active_time_ms total_time_ms max_time_ms last_change_ms prevent_suspend_time_ms".split()
        for f in fields: put("/sys/class/wakeup/wakeup0/"+f, "42\n")
        put("/sys/class/wakeup/wakeup1/name", "PRIVATE_TAG\n")  # incomplete
        p=fs/"proc/123/fd"
        p.mkdir(parents=True)
        (p/"7").symlink_to("/dev/cpu_dma_latency")
        env={**os.environ, "A9_SUSPEND_ROOT":str(fs), "PATH":str(commands)+":"+os.environ["PATH"]}
        def state():
            return {str(p.relative_to(fs)):(p.lstat().st_mode, hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() and not p.is_symlink() else "")
                    for p in fs.rglob("*")}
        before=state()
        def run(cmd):
            r=sp.run(cmd,env=env,text=True,capture_output=True,timeout=20)
            assert r.returncode==0, r.stderr
            out=r.stdout
            assert "PRIVATE_" not in out, out
            assert "wake_lock_tag=WifiSuspend count=1 disabled=1" in out, (out, r.stderr)
            assert "wake_lock_tag=AudioMix count=1" in out
            assert "reported=3 parsed=3 other_tags=1" in out
            assert "source=a9ml_test_awake activations=1" in out
            assert "other_rows=1 other_active=1" in out
            assert "last_failed_dev=phy0" in out and "last_failed_errno=-16" in out
            assert "held_total=2 held_other=1" in out
            assert "source=android0" in out and "incomplete=1" in out
            assert "mem_sleep=[s2idle]" in out
            assert "watchdog_guard=0" in out
            assert "cpu_latency_fd_holders_visible=1" in out
            assert state()==before, "collector changed fixture"
            return out
        native=run(["sh",str(SCRIPT)])
        # Same production script, real Android mksh and Android awk.
        command("awk", 'exec '+str(QEMU)+' '+str(ANDROID/"linker64")+' '+str(ANDROID/"system/bin/awk")+' "$@"\n')
        env["LD_LIBRARY_PATH"]=str(ANDROID/"lib64")
        android=run([str(QEMU),str(ANDROID/"linker64"),str(ANDROID/"system/bin/sh"),str(SCRIPT)])
        assert set(native.splitlines())==set(android.splitlines())
        # Missing/empty tables remain unavailable/zero rows, never an all-clear.
        (fs/"sys/kernel/debug/wakeup_sources").unlink()
        put("/sys/power/suspend_stats/last_failed_dev", "PRIVATE_DEVICE\n")
        command("dumpsys", "exit 1\n")
        r=sp.run([str(QEMU),str(ANDROID/"linker64"),str(ANDROID/"system/bin/sh"),str(SCRIPT)],env=env,text=True,capture_output=True,timeout=20)
        assert r.returncode==0 and "PRIVATE_" not in r.stdout
        assert "power_rc=1 wake_lock_header=0 reported=unavailable" in r.stdout
        assert "last_failed_dev=other" in r.stdout
        assert "header=0 rows=0" in r.stdout and "available=0" in r.stdout
    print("PASS 3 groups: native snapshot/privacy/no mutations; Android mksh+awk parity; unavailable/empty/redacted failure")
if __name__=="__main__": main()
