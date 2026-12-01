# integ37 host adb recovery

User-reported run: main `708ae4e`, logs at
`/home/user/A9-build/mainline/sweep-integ37-f1-20261026` and sibling `.out`.
The saved restart row records one request, request_rc=1, 60 boot probes,
58 offline errors, two successful reads, and no changed boot ID observed.
Subsequent native script pushes fail and cleanup fails. Feature successes,
including rear video, remain separate from this transport failure.

The original code discarded reboot stderr. The saved logs cannot distinguish
a rejected request from adb closing while an accepted reboot disconnects.
Saved kernel/logcat files supply no matching reboot-request diagnostic either.
Thus the precise cause of the historical request_rc=1 remains unknown; a host
offline transport is the recovery lead, not a proved phone reboot failure.

`boot-deadline/adb_host.py` is now shared by acceptance adb calls and onb-root's
push/execute calls. An explicit adb offline response triggers a bounded
`reconnect offline`, followed by get-state. If still positively offline, it
permits one kill-server/start-server pair, then re-probes. A shared command
lock excludes cooperating commands; a same-user /proc client scan also blocks
server restart during other adb clients, including transfers outside the helper.
The long-running adb server is excluded from that client check. Unreadable
process state refuses server restart. The check cannot reserve the launch of
clients outside this helper; it observes them immediately before restarting.

The restart allowance is shared across helper processes until transport
recovers, preventing repeated server kills during a continuing outage. Each
call keeps its original timeout budget. A read, push or root launch retries
once only after an unambiguous offline response with no remote output. Partial
execution, remote failures and timeouts are never replayed. Reboot is always
one request, including when its own error is offline. Boot ID, completed slot B
and post-reinstall health remain necessary for the restart row to pass.

The row retains request_rc and adds request_error_kind (0 unknown/no recognized
error, 1 offline, 2 closed/disconnected/reset/broken pipe, 3 permission or
unauthorized, 4 missing device), request_output_bytes and request_timeout.
`host_adb_*` counters record sweep transport recovery. Raw reboot errors and
device identifiers are not persisted. The acceptance source manifest includes
the helper, so production runtime bundling copies and pins it even when absent
from the base runtime. Existing delivered runtimes are unchanged.

Host verification uses an executable fake adb, including a held fake transfer
and fake server. Five regression groups cover restart reconnect/server fallback,
root push/execute recovery, partial remote failure, busy-client/lock refusal,
one restart across a persistent outage, deadlines, nonoffline errors and the
single reboot request. Existing acceptance, restart/USB, root diagnostics,
runtime staging and lease tests also pass. The lease fixtures now use their
temporary runtime directory: the first run encountered the sandbox's read-only
`/run/user/1000`; both affected cases pass with the isolated fixture environment.

Evidence and exact test commands/results:
`/home/user/A9-build/mainline/integ37-adb-offline/host-checks.json`.
Review tier: author host-plumbing source review and focused regression tests.
No real adb, fastboot, EDL, phone access, sudo, git push or phone run performed.
Hardware recovery remains unverified pending the next owning coordinator run.
