"""RC1-H debug removals and an offline inventory of init's executable paths.

No target code executes. Keep functional hardware owners, kernel fault logic
and standard crash reporting; reject unreviewed diagnostic services/hooks.
"""
import gzip
import hashlib
from pathlib import Path
import re
import shlex

import plain_boot
import artifact_security
import artifacts as a

REMOVE = {
    'etc/a9-wifi/session/tools/strace': 'unused trial syscall tracer; daily native EXITKILL lifetime owner retained',
    'etc/init/init.a9-rpmb-diag.rc': 'unconditional RPMB diagnostic collector',
    'bin/a9-rpmb-diag': 'RPMB diagnostic collector, not the storage driver',
    'etc/init/init.a9ml-audit.rc': 'opt-in development audit-rate override',
    'bin/a9ml-audit': 'development audit-rate override; platform auditctl retained',
    'bin/a9-audio-fe-trace.sh': 'dormant audio ftrace/kprobe experiment',
    'bin/a9-audio-startlog.sh': 'dormant audio logcat capture/clear experiment',
}
DROP_SERVICES = {'a9ml_eink_watch', 'a9ml_drmdebug_off'}
SUSPECT = re.compile(r'debug|diag|trac|watch|log(?:cat|d|ger)|self_?test|bootlog|'
                     r'kdebuginfo|deadman|beacon|perfetto|profcollect|simpleperf|'
                     r'bootstat|dumpstate|bugreport|tombstoned|statsd|incidentd|'
                     r'heapprofd|llkd|uprobestats|gpu_(?:select|setup)|console|rootsh|rootshell|telnet|dropbear', re.I)

# Exact service/executable pairs. Reasons are part of the generated inventory.
KEEP = {
    'vendor.a9ml_logd': ('/system/bin/logd', 'platform-compatible logd fallback only after platform logd stops'),
    'vendor.diag_router': ('/vendor/bin/a9-wifi-sandbox', 'confined MPSS protocol companion, not a diagnostic capture daemon'),
    'a9_time_watch': ('/vendor/bin/a9-time', 'functional time persistence; bounded interval, not trace collection'),
    'a9ml_gpu_setup': ('/system/bin/sh', 'bounded hardware setup; required by graphics startup'),
    'a9ml_gpu_select': ('/system/bin/sh', 'bounded graphics admission before Mesa selection; preserves existing failure fallback'),
    'logd': ('/system/bin/logd', 'standard Android bounded logging/crash reporting'),
    'logd-reinit': ('/system/bin/logd', 'standard one-shot log configuration reload'),
    'logd-auditctl': ('/system/bin/auditctl', 'standard Android audit rate configuration'),
    'tombstoned': ('/system/bin/tombstoned', 'standard native crash collection'),
    'statsd': ('/apex/com.android.os.statsd/bin/statsd', 'standard Android health/statistics service'),
    'incidentd': ('/system/bin/incidentd', 'standard on-request incident collection'),
    'traced': ('/system/bin/traced', 'standard Perfetto session broker; no trace session started by RC1'),
    'traced_probes': ('/system/bin/traced_probes', 'standard Perfetto broker; probes idle without an explicit session'),
    'traced_perf': ('/system/bin/traced_perf', 'standard on-request Perfetto profiler, disabled service'),
    'heapprofd': ('/system/bin/heapprofd', 'standard on-request heap profiler, disabled service'),
    'dumpstate': ('/system/bin/dumpstate', 'standard explicit user bug report, disabled oneshot'),
    'dumpstatez': ('/system/bin/dumpstate', 'standard explicit user bug report, disabled oneshot'),
    'bugreportd': ('/system/bin/dumpstate', 'standard explicit user bug report, disabled oneshot'),
    'lineage-bugreport': ('/system/bin/dumpstate', 'Lineage explicit user bug report, disabled oneshot'),
    'traced_relay': ('/system/bin/traced_relay', 'standard idle Perfetto transport, no RC trace session'),
    'heapprofd_secondary': ('/system/bin/heapprofd', 'standard explicit secondary profiling request, disabled oneshot'),
    'perfetto_trace_on_boot': ('/system/bin/perfetto', 'standard explicit next-boot trace request; disabled by default'),
    'perfetto_persistent_sysui_tracing_for_bugreport': ('/system/bin/perfetto', 'stock debuggable-only trace path; ro.debuggable=0 makes trigger ineligible'),
    'boottrace': ('/system/bin/atrace', 'stock explicit boottrace request, disabled by default'),
    'logcatd': ('/system/bin/logcatd', 'stock explicit logpersist request, disabled by default'),
    'llkd-0': ('/system/bin/llkd', 'stock opt-in hung-task watchdog, disabled by default'),
    'profcollectd': ('/system/bin/profcollectd', 'stock opt-in profile collection, disabled by default'),
    'profcollectctl_set_property': ('/system/bin/profcollectctl', 'stock one-shot profile setting helper'),
    'profcollectctl_reset': ('/system/bin/profcollectctl', 'stock one-shot profile reset helper'),
    'uprobestats': ('/apex/com.android.uprobestats/bin/uprobestats', 'standard Android system statistics, no RC diagnostic capture'),
    'zygote_next': ('/system/bin/zygote_next', 'standard Android runtime, INFO logging flag only'),
    'update_engine': ('/system/bin/update_engine', 'standard platform update daemon logging, no RC tracing'),
    'console': ('/system/bin/sh', 'standard disabled shell-UID console; ro.debuggable=0 makes its init trigger ineligible'),
}
DISABLED = {'traced_perf', 'heapprofd', 'dumpstate', 'dumpstatez', 'bugreportd', 'lineage-bugreport'}
DISABLED |= {'heapprofd_secondary', 'perfetto_trace_on_boot',
             'perfetto_persistent_sysui_tracing_for_bugreport', 'boottrace', 'logcatd', 'llkd-0', 'profcollectd', 'console'}
for suffix, executable in [('32', '/system/bin/boringssl_self_test32'),
                           ('64', '/system/bin/boringssl_self_test64'),
                           ('_apex32', '/apex/com.android.conscrypt/bin/boringssl_self_test32'),
                           ('_apex64', '/apex/com.android.conscrypt/bin/boringssl_self_test64'),
                           ('32_vendor', '/vendor/bin/boringssl_self_test32'),
                           ('64_vendor', '/vendor/bin/boringssl_self_test64')]:
    KEEP['boringssl_self_test'+suffix] = (executable, 'bounded standard cryptographic integrity self-test')

HELPERS = {
    'a9ml-usb.sh': 'bounded UDC discovery then blocking event observer; no polling after fallback removal',
    'a9ml-eink.sh': 'bounded setup/open/close; diagnostic watch and DRM timer removed; fault logic unchanged',
    'a9ml-gpu.sh': 'bounded per-boot graphics admission and failure fallback, not a background diagnostic loop',
    'a9-sensors.sh': 'ADSP/listener liveness supervision every5s; required for hardware ready state/failure handling',
    'a9ml-wifi-session.sh': 'functional radio owner/recovery; no syscall trace collection',
    'coordinator-target.sh': 'confined radio lifetime ownership and bounded cleanup/fault monitors; no syscall logging',
    'a9ml-wrapped-start.sh': 'bounded storage startup and error-only numeric FBE report; no persistent logger',
    'a9-owner-inputs.sh': 'bounded owner-input acquisition, hash loops over finite file lists',
    'a9ml-bluetooth.sh': 'bounded firmware/HCI readiness, not a steady diagnostic task',
    'a9-audio-load.sh': 'bounded ADSP readiness before functional audio module load',
    'a9-video-start': 'bounded module/codec readiness',
    'a9-camera-load': 'bounded camera module readiness',
    'a9ml-module-load.sh': 'bounded module-init readiness',
    'a9ml-wifi-android-start.sh': 'functional Wi-Fi readiness before HAL/supplicant exec',
    'a9ml-wifi-modules.sh': 'finite installed module list',
    'a9ml-stock-radio-prepare.sh': 'finite hash/configuration checks for confined radio startup',
    'a9ml-key-aod.sh': 'explicit key event handling; short input sequencing sleeps only',
    'a9ml-audio.sh': 'finite module list and audio controls',
    'checkpoint_gc': 'standard filesystem checkpoint garbage collection, functional storage maintenance',
}


def sections(text):
    """Init sections; continuation lines are joined before tokenization."""
    result = []
    for line in text.replace('\\\n', ' ').splitlines():
        if not line.strip() or line.lstrip().startswith('#'):
            continue
        if not line[0].isspace():
            result.append([line, []])
        elif result:
            result[-1][1].append(line.strip())
    return result


def quiet_init(text):
    kept = []
    for header, lines in sections(text):
        if header.startswith('service ') and header.split()[1] in DROP_SERVICES:
            continue
        if any(x in header for x in ('vendor.a9ml.eink.watch=', 'vendor.a9ml.drain.suspend=')):
            continue
        lines = [line for line in lines if not (
            line.startswith('setprop vendor.a9.trace.') or
            line.startswith('write /dev/kmsg ') or
            line in ('start a9ml_drmdebug_off', 'write /sys/module/drm/parameters/debug 0x10'))]
        if lines or header.startswith(('service ', 'import ')):
            kept.append(header+'\n'+''.join('    '+line+'\n' for line in lines))
    return '\n'.join(kept)


def quiet_eink(text):
    # Drop only diagnostic subcommands/sidecar. setup/open/close and all fault,
    # power and readback behavior are preserved byte-for-byte outside these edits.
    for name in ('msm_task_start', 'msm_slow_diag'):
        text, count = re.subn(r'(?ms)^'+name+r'\(\) \{\n.*?^}\n', '', text)
        if count != 1:
            raise ValueError('selected diagnostic function differs: '+name)
    # The removed observer was the only caller of these read-only snapshots.
    # Power guards use separate functions and remain unchanged.
    for name in ('snapshot_fault', 'fault_context', 'fault_number', 'fault_now', 'kmsg_window'):
        text, count = re.subn(r'(?ms)^'+name+r'\(\) \{\n.*?^}\n', '', text)
        if count != 1:
            raise ValueError('selected observer function differs: '+name)
    text, count = re.subn(r'(?ms)^drmdebug-off\)\n.*?^close\)\n', 'close)\n', text)
    if count != 1:
        raise ValueError('selected E Ink diagnostic cases differ')
    text = text.replace('\tmsm_start=$(msm_task_start "$msm_pid")\n', '')
    text = text.replace('\t( sleep 5; msm_slow_diag "$msm_pid" "$msm_start" ) &\n', '')
    text = text.replace('; setprop vendor.a9ml.eink.watch 1; exit 0;', '; exit 0;')
    return text


def delta(root, changed):
    root = Path(root)
    for name in ('etc/init/hw/init.hlte556n.rc', 'etc/init/init.a9ml-eink.rc', 'etc/init/init.a9-time.rc'):
        original = changed[name].decode() if name in changed else (root/name).read_text()
        changed[name] = quiet_init(original).encode()
    for p in sorted((root/'etc/init').rglob('*.rc')):
        name = str(p.relative_to(root))
        if name not in REMOVE and name not in changed and 'setprop vendor.a9.trace.' in p.read_text():
            changed[name] = quiet_init(p.read_text()).encode()
    changed['bin/a9ml-eink.sh'] = quiet_eink((root/'bin/a9ml-eink.sh').read_text()).encode()
    return [name for name in REMOVE if (root/name).exists()]


def inventory(trees, boot=None, extra_rc=None):
    """Record every service/action, helper loop and diagnostic decision.

    This inventories installed definitions, including disabled definitions,
    instead of pretending to simulate Android's complete runtime property graph.
    """
    services, actions, scripts, errors = [], [], [], []
    rc = {}
    rc.update(extra_rc or {})
    for partition, tree in trees.items():
        for p in sorted(Path(tree).rglob('*.rc')):
            if p.is_file() and not p.is_symlink():
                rc['/'+partition+'/'+str(p.relative_to(tree))] = p.read_text()
        for p in Path(tree).rglob('*.apk'):
            if re.search(r'a9.*(?:fixture|smoke|probe|test)', p.name, re.I):
                errors.append('A9 diagnostic fixture APK remains: '+p.name)
        for name in REMOVE:
            if partition == 'vendor' and (Path(tree)/name).exists():
                errors.append('removed diagnostic member remains: /vendor/'+name)
    if boot is not None:
        _, blobs = plain_boot.unpack(boot)
        entries = plain_boot.read_cpio(gzip.decompress(blobs[1]))
        for name, (_, data) in entries.items():
            if name.endswith('.rc'):
                rc['/boot/'+name] = data.decode()
            if any(word in name.lower() for word in ('bootlog', 'logger', 'magisk', 'deadman')):
                errors.append('diagnostic ramdisk member: '+name)
        try:
            artifact_security.validate_boot_arguments(boot,require_primary=False)
        except ValueError as error:
            errors.append(str(error))
        flags = (boot[64:576].split(b'\0')[0]+b' '+boot[608:1632].split(b'\0')[0]).decode().split()
        fdt = a.load('rc1h_boot_flags', a.KIT/'scripts/mainline/boot-deadline/build-idle-c2.py')
        dt = fdt.fdt_properties(blobs[4])
        flags += dt.get('/chosen/bootargs', b'').decode().strip('\0').split()
        for flag in flags:
            if re.match(r'(?:ftrace|trace_event|trace_buf_size|initcall_debug|dyndbg|drm\.debug|a9ml\.drmdebug_s|androidboot\.a9_deadline)(?:=|$)', flag) or flag == 'no_console_suspend':
                errors.append('debug boot flag: '+flag.split('=')[0])
    for path, text in sorted(rc.items()):
        for header, lines in sections(text):
            if header.startswith('service '):
                words = shlex.split(header)
                name, command = words[1], words[2:]
                row = {'path': path, 'name': name, 'command': command, 'options': lines,
                       'diagnostic': bool(SUSPECT.search(' '.join([name]+command)))}
                if row['diagnostic']:
                    rule = KEEP.get(name)
                    if not rule or not command or rule[0] != command[0] or (name in DISABLED and 'disabled' not in lines):
                        errors.append('non-allowlisted diagnostic service: '+name)
                    else:
                        row['keep_reason'] = rule[1]
                    if name == 'console' and ('user shell' not in lines or 'seclabel u:r:shell:s0' not in lines):
                        errors.append('console is not the stock disabled shell-UID service')
                for token in command:
                    if not token.startswith(('/vendor/', '/system/')):
                        continue
                    part, _, relative = token.lstrip('/').partition('/')
                    if part not in trees:
                        continue
                    target = Path(trees[part])/relative
                    # SYSTEM is system-as-root in the extracted raw image.
                    if part == 'system' and not target.exists():
                        target = Path(trees[part])/'system'/relative
                    if not target.is_file() or target.is_symlink():
                        continue
                    data = target.read_bytes()
                    if data.startswith(b'#!') and SUSPECT.search(data.decode(errors='replace')):
                        reason = HELPERS.get(target.name)
                        if not reason:
                            errors.append('non-allowlisted diagnostic service helper: '+name)
                        else:
                            row['helper_keep_reason'] = reason
                services.append(row)
            elif header.startswith('on '):
                actions.append({'path': path, 'trigger': header, 'commands': lines})
                for line in lines:
                    launch = re.match(r'^(?:start|restart|exec_start)\s+(\S+)$', line)
                    if launch and launch[1] in DISABLED and launch[1] != 'llkd-0':
                        request = re.search(r'property:(?:persist\.debug\.|persist\.heapprofd\.|traced\.lazy\.|'
                                            r'debug\.atrace\.|logd\.logpersistd|ro\.debuggable=1|'
                                            r'persist\.device_config\.profcollect)', header)
                        if not request:
                            errors.append('on-request diagnostic launched without explicit request: '+launch[1])
                    if re.search(r'\b(?:strace|trace-cmd|simpleperf)\b|kdebuginfo|bootlog|setprop vendor\.a9\.trace\.|/sys/kernel/(?:debug/)?tracing', line):
                        permission = (path.startswith('/system/') and Path(path).name in ('init.rc','atrace.rc','perfetto.rc') and
                                      line.split()[0] in ('chmod','chown','mkdir','restorecon','restorecon_recursive','mount','rm'))
                        standard = path.startswith('/system/') and Path(path).name in ('init.rc','atrace.rc', 'perfetto.rc')
                        if permission or (standard and ('property:' in header or line.endswith(' 0'))):
                            actions[-1]['keep_reason'] = 'standard Android tracing permissions, explicit request or tracing disable action; no RC capture'
                        else:
                            errors.append('diagnostic init action: '+path+' '+line.split()[0])
    # All installed shell helpers, including dormant ones, are accounted for.
    for partition, tree in trees.items():
        for p in sorted(Path(tree).rglob('*')):
            if p.is_symlink() or not p.is_file() or p.stat().st_size > 512*1024:
                continue
            data = p.read_bytes()
            if not data.startswith(b'#!'):
                continue
            text = data.decode(errors='replace')
            loops = [{'line': i, 'text': line.strip()} for i,line in enumerate(text.splitlines(),1)
                     if re.search(r'^\s*(?:while|until)\b|\bsleep\s', line) and not line.lstrip().startswith('#')]
            hooks = [{'line': i, 'text': line.strip()} for i,line in enumerate(text.splitlines(),1)
                     if re.search(r'\b(?:strace|logcat|ftrace|kdebuginfo|bootlog|watchdog)\b', line) and not line.lstrip().startswith('#')]
            if loops or hooks:
                scripts.append({'path': '/'+partition+'/'+str(p.relative_to(tree)),
                                'sha256': hashlib.sha256(data).hexdigest(), 'loops': loops, 'hooks': hooks,
                                'keep_reason': HELPERS.get(p.name, 'platform helper, not RC-added' if partition == 'system' else None)})
                if partition == 'vendor' and hooks and p.name not in HELPERS:
                    errors.append('non-allowlisted diagnostic helper: '+p.name)
    return {'status': 'PASS' if not errors else 'FAIL', 'services': services,
            'actions': actions, 'helper_loops_and_hooks': scripts, 'errors': errors,
            'scope': 'static installed init definitions/helper text; no runtime CPU/drain measurement'}


def require(trees, boot=None):
    result = inventory(trees, boot)
    if result['errors']:
        raise ValueError('; '.join(result['errors']))
    return result
