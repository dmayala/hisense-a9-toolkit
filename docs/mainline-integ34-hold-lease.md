# Integ34 hold lease: host-only investigation, 2026-10-26

Evidence: `/home/user/A9-build/mainline/sweep-integ34-f1-20261026`.
No device commands, phone operations, image changes or pushes were performed.

`hold-lease.log` contains 118 successful renewals and 28 failures. The failures
are consecutive, after seven successes, followed by 111 successes. All 28
numbered `onb-root-failed-*.sh` files contain the lease request. Their host
mtimes span 07:26:29.679–07:27:52.672 UTC (83 seconds). Their remaining owner
budgets run from 6775 to 6692 seconds: about 425–508 seconds into the 7200-second
hold. They returned quickly enough for the existing three-second retry cadence;
these are not ten-second outer timeouts. The saved acceptance result confirms
one intentional warm restart, two saved boots, and successful post-restart
health. This is consistent with a transient restart/transport/root-startup
outage, rather than a persistent inability to set the vendor property.

The exact failed operation cannot be recovered from these artifacts.
`onb-root.py` saves the submitted script on push, execution and remote-status
failures alike. The keeper discarded its stdout and stderr, including its
fixed phase/return-code/error-kind records. A saved script alone does not prove
execution reached `setprop`, nor distinguish an unavailable transport from a
root listener or remote command failure. The saved bounded kernel logs contain
no matching root/deadman denial to resolve this. Do not attribute these 28
failures to SELinux or to the timeout mismatch below.

The host fix retains the helper's fixed numeric diagnostics in `hold-lease.log`
without forwarding arbitrary output or identifiers. It also fixes a separate
timeout mismatch introduced when the keeper began using the root helper:
the outer wait was ten seconds, but the helper allowed thirty seconds for push
and seventy for execution. A slow request could lose its diagnostic and leave
its adb client behind. The keeper now requests a shared eight-second helper
budget inside its ten-second outer wait. Other callers retain the existing
per-operation maxima, under a default total budget of 100 seconds. No heartbeat
starts if the owner expires during the root request, and the heartbeat wait is
bounded by the remaining owner budget.

The deadman was not disabled. Its phase-two loop continues while the normal
hold is active or `held()` succeeds, and always breaks at the uptime cap.
`held()` requires a fresh file (age strictly below 600 seconds) and uptime below
the larger of the default 7200 seconds and the property, whose extension is
limited to 21600 seconds. A reboot clears the volatile lease/property; the
same host owner deadline recreates them after reconnect. Renewals every minute
permit holds beyond 7200 seconds, up to the six-hour cap. A permanent renewal
failure would allow the deadman to fire when the normal hold has expired and
the heartbeat is absent/stale, or at the uptime cap even during the normal
hold. Reboot is requested then; the existing 90-second sysrq fallback remains.
Integ34's early transient outage and subsequent 111 successes do not predict a
failure on a longer hold within that cap. They also do not qualify hardware
behavior beyond the measured 7200-second run.

Validation: `python3 -B tests/test-hold-lease.py`, five tests, passed. Actual
Android shell under QEMU checks lease/property behavior through reboot, beyond
7200 seconds, and at the 600-second freshness/six-hour boundaries. The actual
root helper against a fake executable checks push failure categorization,
execution timeout with its client reaped, successful retry, sanitized output,
and refusal to heartbeat after owner expiry. Parent-death handling still
passes. This is a host plumbing fix; no independent review or phone validation
was performed.
