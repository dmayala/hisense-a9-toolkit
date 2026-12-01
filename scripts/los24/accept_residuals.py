#!/usr/bin/env python3
"""R20 opt-in sections. Invoked by accept-phone.sh after its muted/root/user preflight.
Only the coordinator executes this against hardware. Host tests inject a fake adb.
"""
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shlex
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET

PARTS = 'org.a9.parts/.EInkSettingsActivity'
LOOK = 'a9_eink_look'
READER_PACKAGE = 'org.a9.readerfixture'
READER_COMPONENT = READER_PACKAGE + '/.KeyCapture'
READER_TITLE = 'Use volume keys while screen is off'
READER_SETTINGS = (('system', 'a9_eink_volume_page_keys'),
                   ('secure', 'eink_reader_keys'),
                   ('system', 'a9_eink_volume_key_shortcuts'))
# The optional KTD3137 edge ICs are disabled in the A9 DT. The two AW99703
# center channels are the enabled frontlight outputs on this device.
READER_LEDS = ('for n in a9:warm:center a9:white:center; '
               'do cat /sys/class/leds/$n/brightness || exit; done')
READER_RELEASE = ('sendevent /dev/input/event1 1 114 0; '
                  'sendevent /dev/input/event1 0 0 0')
READER_PRESS = ("set -e; trap '" + READER_RELEASE + "' EXIT; trap 'exit 143' HUP INT TERM; "
                'sendevent /dev/input/event1 1 114 1; sendevent /dev/input/event1 0 0 0; '
                'sleep 0.06; ' + READER_RELEASE + '; trap - EXIT HUP INT TERM')
STATUS = 'for f in /sys/devices/platform/eink-display/drm/card*/card*-*/eink/status; do cat "$f"; done'
MODE = 'for f in /sys/devices/platform/eink-display/drm/card*/card*-*/eink/mode; do cat "$f"; done'
OVERLAYS = ('org.a9.overlay.font.atkinson', 'org.a9.overlay.eink.systemui',
            'org.a9.overlay.eink.settings', 'org.a9.overlay.eink.launcher')


class Miss(Exception):
    """Fixed public reason only; private probe diagnostics stay in section text."""


class Interrupted(Miss):
    pass


def need(ok, reason):
    if not ok:
        raise Miss(reason)


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def bounds(node):
    m = re.fullmatch(r'\[(\d+),(\d+)\]\[(\d+),(\d+)\]', node.get('bounds', ''))
    need(m, 'UI node has no valid bounds')
    x, y, xx, yy = map(int, m.groups())
    need(xx > x and yy > y, 'UI node has empty bounds')
    return x, y, xx, yy


def center(node):
    x, y, xx, yy = bounds(node)
    return (x + xx) // 2, (y + yy) // 2


def scroll_command(x, low, high):
    # Sample for the gesture child's whole lifetime, including input's startup.
    # A fixed two-second sampler can finish before a late fast transition.
    gestures = ' && '.join(f'input swipe {x} {a} {x} {b} 1800'
                           for a, b in ((low, high), (high, low), (low, high)))
    return ('sample_mode() { read up rest < /proc/uptime; printf "%s " "$up"; ' + MODE + '; }; '
            '(' + gestures + ') >/dev/null & gesture=$!; '
            'while kill -0 "$gesture" 2>/dev/null; do sample_mode; sleep 0.1; done; '
            'wait "$gesture"; gesture_rc=$?; sample_mode; exit "$gesture_rc"')


class Residual:
    def __init__(self, section, out):
        self.section, self.out = section, Path(out)
        self.saved = []
        self.remote = None
        self.moves = []
        self.initial_look = None
        self.look_changed = False
        self.failed = False
        self.ui_index = 0

    def record(self, status, detail):
        with (self.out / 'summary.tsv').open('a') as f:
            f.write(f'{self.section}\t{status}\t{detail}\n')
        if status == 'FAIL':
            self.failed = True

    def note(self, text):
        with (self.out / (self.section + '.txt')).open('a') as f:
            f.write(text + '\n')

    def private_tail(self, value):
        if isinstance(value, bytes):
            value = value.decode('utf-8', errors='replace')
        value = value.replace(os.environ.get('A9_SERIAL', '') or '\0', '<device>')
        if self.remote:
            value = value.replace(self.remote, '<probe_dir>')
        value = re.sub(r'/data/local/tmp/a9-r20-[0-9a-f]+', '<probe_dir>', value)
        return '\n'.join(value.splitlines()[-12:])[-2048:]

    def adb(self, *args, binary=False, timeout=25, label=None, allow_failure=False):
        # ClearKey evidence must exist even if the very first push/launch fails.
        # Never log the adb -s argument or arbitrary stdout/codec logs.
        diagnostic = self.section in ('clearkey_decrypt', 'gnss_fix', 'torch_af', 'reader_keys')
        label = label or ('shell step' if args[0] == 'shell' else str(args[0]))
        try:
            r = subprocess.run(['adb', '-s', os.environ['A9_SERIAL'], *map(str, args)],
                               stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, timeout=timeout, check=False)
        except (OSError, subprocess.TimeoutExpired) as error:
            if diagnostic:
                self.note(f'adb step={label} rc={"timeout" if isinstance(error, subprocess.TimeoutExpired) else "unavailable"}'
                          + ' stderr_tail=' + json.dumps(self.private_tail(getattr(error, 'stderr', None) or str(error))))
            raise Miss('adb transport unavailable or timed out') from None
        if diagnostic:
            self.note(f'adb step={label} rc={r.returncode} stderr_tail=' + json.dumps(self.private_tail(r.stderr)))
        need(allow_failure or r.returncode == 0, 'adb command failed; inspect private section text')
        result = r.stdout if binary else r.stdout.decode('utf-8', errors='replace').replace('\r', '').strip()
        return (result, r.returncode) if allow_failure else result

    def r(self, command, **kwargs):
        return self.adb('shell', command, **kwargs)

    def get(self, ns, key):
        return self.r(f'settings --user 0 get {ns} {key}')

    def put(self, ns, key, value):
        self.r(f'settings --user 0 put {ns} {key} {shlex.quote(value)}')

    def save(self, ns, key):
        value = self.get(ns, key)
        self.saved.append((ns, key, value))
        # These fixed keys contain only feature state, not app/account data.
        with (self.out / 'settings-before.tsv').open('a') as f:
            f.write(f'{ns}\t{key}\t{value}\n')
        return value

    def ui(self, label):
        self.ui_index += 1
        raw = ''
        try:
            raw = self.r('uiautomator dump /data/local/tmp/a9-accept-ui.xml >/dev/null && cat /data/local/tmp/a9-accept-ui.xml')
            root = ET.fromstring(raw[raw.index('<hierarchy'):raw.index('</hierarchy>') + 12])
        except (Miss, ValueError, ET.ParseError):
            self.ui_miss(raw, label)
        return root, raw

    def ui_miss(self, raw, label):
        name = f'{self.section}-ui-miss-{self.ui_index:03d}.xml'
        (self.out / name).write_text(raw)
        self.note(f'UI miss={label}; private hierarchy={name}')
        raise Miss('UI target unavailable; inspect private hierarchy')

    def ui_center(self, node, raw):
        try:
            return center(node)
        except Miss:
            self.ui_miss(raw, 'valid target bounds')

    def start(self, component, *args):
        reply = self.r('am start -W -n ' + shlex.join((component, *args)))
        need(not re.search(r'(?mi)^(?:Error|Exception)', reply), 'activity did not start')
        time.sleep(1)

    def foreground(self, component=None, home=False):
        # Look overlays restart SystemUI/Launcher. The restarted keyguard/shade
        # can cover an otherwise successful am start, including during restore.
        self.r('input keyevent KEYCODE_WAKEUP')
        self.r('wm dismiss-keyguard')
        self.r('cmd statusbar collapse')
        if component:
            self.start(component)
        if home:
            self.r('input keyevent KEYCODE_HOME')
            self.r('input keyevent KEYCODE_HOME')
            time.sleep(1)

    def look(self, on):
        for attempt in range(3):
            try:
                self.look_once(on)
                break
            except Interrupted:
                raise
            except Miss:
                if attempt == 2:
                    raise
                self.note(f'look foreground/readback retry={attempt + 1}')
                time.sleep(2)
        self.foreground(home=True)

    def look_once(self, on):
        self.foreground(PARTS)
        root, raw = self.ui('E Ink look')
        nodes = [n for n in root.iter('node') if n.get('package') == 'org.a9.parts'
                 and n.get('content-desc') == 'E Ink look' and n.get('checkable') == 'true'
                 and n.get('class', '').endswith('.Switch') and n.get('enabled') == 'true']
        if len(nodes) != 1 or nodes[0].get('checked') not in ('true', 'false'):
            self.ui_miss(raw, 'E Ink look Switch')
        if (nodes[0].get('checked') == 'true') != on:
            self.look_changed = True  # Set before the tap, including a lost reply.
            x, y = self.ui_center(nodes[0], raw)
            self.r(f'input tap {x} {y}')
            time.sleep(3)
        need(self.get('secure', LOOK) == str(int(on)), 'look setting readback mismatch')
        overlays = self.r('cmd overlay list --user 0')
        for pkg in OVERLAYS:
            need(re.search(r'(?m)^\[' + ('x' if on else ' ') + r'\] ' + re.escape(pkg) + r'$', overlays),
                 'look overlay group readback mismatch')
        self.note(f'look={int(on)} four_overlay_states_match=true')

    def launcher(self):
        raw = self.r('cmd package resolve-activity --brief --user 0 -a android.intent.action.MAIN -c android.intent.category.HOME')
        matches = re.findall(r'^([\w.]+)/(?:[\w.$]+)$', raw, re.M)
        need(len(matches) == 1 and re.fullmatch(r'(?:com\.android\.launcher3|org\.lineageos\.trebuchet)', matches[0]),
             'supported Launcher3/Trebuchet must be the default Home')
        return matches[0]

    def active_database(self, on, pkg):
        # ModelDbController(e0787d9) uses LauncherPrefs.DB_FILE (idp.dbFile
        # during a look change); DeviceGridState writes it back after loading.
        # Native is the selected stock grid, e.g. launcher_4_by_5.db, and need
        # not be launcher.db. Never guess among stale DBs with matching titles.
        text = self.r(f'cat /data/user/0/{pkg}/shared_prefs/com.android.launcher3.prefs.xml')
        try:
            prefs = ET.fromstring(text)
        except ET.ParseError:
            raise Miss('launcher active DB preference unreadable') from None
        names = [n.text for n in prefs.findall('string') if n.get('name') == 'migration_src_db_file']
        need(len(names) == 1 and re.fullmatch(r'launcher[\w]*\.db', names[0] or ''),
             'launcher active DB preference unavailable')
        name = names[0]
        need((name == 'launcher_eink_home.db') == on, 'launcher look/active DB not settled')
        return name

    def database(self, on, pkg, expected_name=None):
        for attempt in range(3):
            try:
                self.foreground()  # Preserve the page selected by page().
                return self.database_once(on, pkg, expected_name)
            except Interrupted:
                raise
            except Miss:
                if attempt == 2:
                    raise
                self.note(f'launcher DB/UI settle retry={attempt + 1}')
                time.sleep(2)

    def database_once(self, on, pkg, expected_name=None):
        # SQLite copies stay private and temporary. Include WAL; never copy a DB
        # back to the phone or update it directly. A torn copy fails integrity.
        base = f'/data/user/0/{pkg}/databases'
        name = self.active_database(on, pkg)
        need(expected_name is None or name == expected_name, 'launcher active DB changed unexpectedly')
        root, raw = self.ui('Home workspace')
        visible = [n for n in root.iter('node') if n.get('package') == pkg
                   and n.get('resource-id', '').endswith('/icon') and n.get('text')]
        # Launcher BubbleTextViews often have no resource-id. Require exact DB
        # title, long-clickability and the Home package instead of a loose label.
        if not visible:
            visible = [n for n in root.iter('node') if n.get('package') == pkg
                       and n.get('long-clickable') == 'true' and n.get('text')]
        with tempfile.TemporaryDirectory(prefix='a9-db-') as tmp:
            db = Path(tmp) / name
            self.adb('pull', f'{base}/{name}', db)
            wal = f'{base}/{name}-wal'
            # Only skip an optional WAL; inconsistent DB copies refuse below.
            if self.r(f'if test -f {wal}; then echo present; else echo absent; fi') == 'present':
                self.adb('pull', wal, str(db) + '-wal')
            try:
                with sqlite3.connect(db) as conn:
                    need(conn.execute('PRAGMA quick_check').fetchone() == ('ok',), 'launcher DB snapshot inconsistent')
                    conn.row_factory = sqlite3.Row
                    rows = [dict(r) for r in conn.execute('SELECT _id,title,container,screen,cellX,cellY,spanX,spanY,itemType FROM favorites')]
            except sqlite3.Error:
                raise Miss('launcher DB snapshot unreadable') from None
        paired = []
        for row in rows:
            if row['container'] != -100 or row['spanX'] != 1 or row['spanY'] != 1 or row['itemType'] not in (0, 1, 6):
                continue
            nodes = [n for n in visible if n.get('text') == row['title']]
            if len(nodes) == 1:
                paired.append((row, self.ui_center(nodes[0], raw)))
        if not paired or len({r['screen'] for r, _ in paired}) != 1:
            self.ui_miss(raw, 'active DB shortcuts visible on one Home page')
        return (name, rows, paired), root, raw

    def layout(self, on, pkg):
        data, root, raw = self.database(on, pkg)
        name, rows, paired = data
        # Fit actual cell centers in each axis; refuse nonuniform/ambiguous UI.
        # At least two observed cells per axis prevents invented tap geometry.
        axes = []
        for key, axis in (('cellX', 0), ('cellY', 1)):
            points = [(r[key], xy[axis]) for r, xy in paired]
            n = len(points)
            meanx = sum(p[0] for p in points) / n
            meany = sum(p[1] for p in points) / n
            denom = sum((x - meanx)**2 for x, y in points)
            if denom == 0:
                self.ui_miss(raw, 'workspace cell spacing')
            step = sum((x - meanx)*(y - meany) for x, y in points) / denom
            offset = meany - step*meanx
            if step < 30 or max(abs(offset + step*x - y) for x, y in points) > 12:
                self.ui_miss(raw, 'uniform workspace geometry')
            axes.append((offset, step))
        workspaces = [n for n in root.iter('node') if n.get('package') == pkg
                      and n.get('resource-id', '').endswith('/workspace')]
        if len(workspaces) != 1:
            self.ui_miss(raw, 'Home workspace bounds')
        try:
            box = bounds(workspaces[0])
        except Miss:
            self.ui_miss(raw, 'valid workspace bounds')
        screen = paired[0][0]['screen']
        screens = sorted({r['screen'] for r in rows if r['container'] == -100})
        need(screens and screens[0] == screen, 'start Home on its first workspace page')
        # Full E Ink Home has 4x4 occupied cells. Move to a free cell on the
        # existing next page, rather than dropping on another icon (a folder).
        for target_screen in screens[:2]:
            occupied = {(r['cellX']+x, r['cellY']+y) for r in rows
                        if r['container'] == -100 and r['screen'] == target_screen
                        for x in range(r['spanX']) for y in range(r['spanY'])}
            for y in range(0, max(r['cellY'] for r, _ in paired) + 2):
                for x in range(min(r['cellX'] for r, _ in paired), max(r['cellX'] for r, _ in paired) + 1):
                    point = tuple(round(offset + step*v) for (offset, step), v in zip(axes, (x, y)))
                    if (x, y) in occupied or not (box[0] + axes[0][1]/2 <= point[0] <= box[2] - axes[0][1]/2
                            and box[1] + axes[1][1]/2 <= point[1] <= box[3] - axes[1][1]/2):
                        continue
                    row, origin = paired[0]
                    return name, rows, row, origin, point, (x, y), target_screen, box, screens[:2]
        self.ui_miss(raw, 'vacant cell in first two existing Home pages')

    def page(self, move, moved):
        self.foreground(home=True)
        screen = move['screen'] if moved else move['row']['screen']
        if screen != move['screens'][0]:
            x1, y1, x2, y2 = move['box']
            self.r(f'input swipe {x2-60} {(y1+y2)//2} {x1+60} {(y1+y2)//2} 500')
            time.sleep(1)

    def drag(self, move, reverse=False):
        origin, target = (move['point'], move['origin']) if reverse else (move['origin'], move['point'])
        if move['screen'] == move['row']['screen']:
            self.r('input draganddrop ' + ' '.join(map(str, (*origin, *target, 800))))
        else:
            # DOWN/long hold/MOVE into edge hover/finish runs in one shell.
            # Always release UP, even when a command in the gesture fails.
            edge = move['box'][0] + 3 if reverse else move['box'][2] - 3
            x, y = origin; xx, yy = target
            self.r(f'input motionevent DOWN {x} {y}; sleep 0.8; '
                   f'input motionevent MOVE {edge} {y}; sleep 1.5; '
                   f'input motionevent MOVE {xx} {yy}; sleep 0.3; input motionevent UP {xx} {yy}')
        time.sleep(2)

    def move(self, on, pkg):
        name, before, row, origin, point, cell, screen, box, screens = self.layout(on, pkg)
        move = dict(on=on, pkg=pkg, name=name, before=before, row=row,
                    origin=origin, point=point, cell=cell, screen=screen, box=box, screens=screens)
        self.moves.append(move)  # Retain recovery information before mutation.
        self.drag(move)
        self.verify_move(move, moved=True)
        return move

    def verify_move(self, move, moved, quiet=False):
        self.page(move, moved)
        (name, rows, paired), root, raw = self.database(move['on'], move['pkg'], move['name'])
        expected = [dict(r) for r in move['before']]
        if moved:
            for row in expected:
                if row['_id'] == move['row']['_id']:
                    row['cellX'], row['cellY'] = move['cell']
                    row['screen'] = move['screen']
        if name != move['name'] or sorted(rows, key=lambda r: r['_id']) != sorted(expected, key=lambda r: r['_id']):
            if quiet:
                raise Miss('workspace still contains its test edit')
            self.ui_miss(raw, 'workspace edit DB preservation')
        nodes = [n for n in root.iter('node') if n.get('package') == move['pkg']
                 and n.get('text') == move['row']['title'] and n.get('long-clickable') == 'true']
        if len(nodes) != 1 or math.dist(self.ui_center(nodes[0], raw), move['point'] if moved else move['origin']) > 18:
            self.ui_miss(raw, 'shortcut visible at retained cell')
        self.note(f"look={int(move['on'])} db={name} shortcut_id={move['row']['_id']} cell_verified=true moved={str(moved).lower()}")

    def workspace(self):
        value = self.get('secure', LOOK)
        need(value in ('null', '0', '1'), 'invalid initial look setting')
        self.initial_look = value
        self.initial_on = self.initial_look != '0'
        # Record a same-boot marker; old FATALs and unrelated apps cannot fail it.
        self.marker = 'a9r20-' + os.urandom(12).hex()
        self.r(f'log -t A9Accept {self.marker}')
        pkg = self.launcher()
        self.look(True)
        self.move(True, pkg)
        self.look(False)
        self.move(False, pkg)
        self.look(True)
        self.verify_move(self.moves[0], True)
        self.look(False)
        self.verify_move(self.moves[1], True)
        self.check_crashes(pkg)
        self.record('PASS', 'D12/Y12 both workspace shortcut edits retained in DB and Home UI; zero fresh launcher FATALs')

    def check_crashes(self, pkg):
        log = self.r('logcat -d -v brief -s A9Accept:I AndroidRuntime:E')
        start = log.rfind(self.marker)
        need(start >= 0, 'fresh launcher crash marker unavailable')
        tail = log[start:]
        # FATAL block and package identity must occur together, with no log clear.
        fatal = any(pkg in block for block in re.split(r'(?=FATAL EXCEPTION:)', tail)[1:])
        need(not fatal, 'fresh launcher FATAL observed')
        self.note('launcher_fatals=0')

    def counters(self, label):
        raw = self.r(STATUS)
        self.note(label + '\n' + raw)
        # session and rail_session repeat field names: use exactly session.
        line = re.search(r'(?m)^session (.+)$', raw)
        need(line, 'E Ink session counters unavailable')
        fields = dict(re.findall(r'(\w+) (\d+)', line[1]))
        need(all(k in fields for k in ('id', 'clear_started', 'clear_done', 'transition_done')), 'E Ink counters incomplete')
        return {k: int(v) for k, v in fields.items()}

    def dynamic_refresh(self):
        props = {}
        for suffix in ('dyn_refresh', 'activity_clear', 'lock_mode', 'dyn_events', 'dyn_window_ms', 'dyn_restore_ms', 'activity_rearm_ms', 'activity_delay_ms'):
            value = self.r('getprop ro.vendor.a9ml.eink.' + suffix)
            need(value == '' or re.fullmatch(r'[0-9]+', value), 'invalid installed E Ink policy property')
            props[suffix] = value
            self.note(f'ro.vendor.a9ml.eink.{suffix}={value or "absent"}')
        self.note('Parts Store.K_DYNAMIC=system/a9_eink_dynamic_refresh; events carry sv/ac; user default off')
        if props['dyn_refresh'] != '1' or props['activity_clear'] != '1' or props['lock_mode'] == '1':
            self.record('BLOCKED', 'E06 installed immutable dynamic/activity opt-ins absent or mode locked; no ro.* writes')
            return
        for ns, key in (('system', 'a9_eink_dynamic_refresh'), ('system', 'a9_eink_default_mode'),
                        ('system', 'a9_eink_app_modes'), ('system', 'a9_eink_clear_every')):
            self.save(ns, key)
        self.note('mode_before=' + self.r(MODE))
        self.put('system', 'a9_eink_dynamic_refresh', '0')
        self.put('system', 'a9_eink_app_modes', '')
        self.put('system', 'a9_eink_clear_every', '0')
        self.put('system', 'a9_eink_default_mode', '0')  # Clear rest mode, normal Parts API.
        # Native Preference RecyclerView with a long list, rather than a homepage
        # that may retain a position at the end. Avoid SPA/Compose app lists,
        # whose internal scroll does not necessarily call View.onScrollChanged.
        self.start('com.android.settings/.Settings$AccessibilitySettingsActivity')
        settle = (max(6000, min(9999, int(props['activity_rearm_ms'] or '6000'))) + 500) / 1000
        time.sleep(settle)  # Let earlier activity clear/rearm settle before sampling.
        root, raw = self.ui('E06 native scroll list')
        lists = [n for n in root.iter('node') if n.get('package') == 'com.android.settings'
                 and n.get('scrollable') == 'true' and n.get('enabled') == 'true']
        if not lists:
            self.ui_miss(raw, 'E06 native scroll list')
        rects = [bounds(n) for n in lists]
        left, top, right, bottom = max(rects, key=lambda r: (r[2]-r[0])*(r[3]-r[1]))
        need(right - left >= 100 and bottom - top >= 400, 'E06 scroll list too small for drag')
        x = (left + right) // 2
        high, low = top + (bottom-top)//5, bottom - (bottom-top)//5
        self.note(f'scroll_target=Settings$AccessibilitySettingsActivity; bounds={left},{top},{right},{bottom}; '
                  f'drags=3 alternating; x={x}; y={low}<->{high}; duration_ms=1800; sample_interval_ms=100')
        self.put('system', 'a9_eink_dynamic_refresh', '1')
        need(self.get('system', 'a9_eink_dynamic_refresh') == '1', 'Parts dynamic opt-in readback failed')
        need(self.r(MODE) == '515', 'Clear rest mode unavailable before scroll; cannot attribute fast mode')
        before = self.counters('before_scroll')
        # Real motion in both directions gives a usable stroke even at an edge.
        # No forged broadcasts/direct sv/ac writes or threshold changes.
        samples = self.r(scroll_command(x, low, high)).splitlines()
        self.note('scroll_mode_timeline=' + ','.join(samples))
        parsed = [re.fullmatch(r'(\d+\.\d+) (513|515|518|521)', s) for s in samples]
        need(parsed and all(parsed), 'scroll mode samples unavailable')
        modes = [m[2] for m in parsed]
        times = [float(m[1]) for m in parsed]
        self.note(f'scroll_sample_count={len(samples)}; span_ms={round((times[-1]-times[0])*1000)}; '
                  f'max_gap_ms={round(max((b-a for a,b in zip(times,times[1:])), default=0)*1000)}')
        after = self.counters('after_scroll')
        self.note('sampled_scroll_modes=' + ','.join(sorted(set(modes))))
        # Kernel session IDs count completed HV power-ups, not app/test sessions.
        # Idle power-down between UI updates is normal; its next power-up resets
        # every per-session counter. Mode samples survive that boundary.
        self.note(f'power_session_scroll={before["id"]}->{after["id"]}; counters reset on power-up')
        need(after['id'] >= before['id'], 'E Ink power-session counter went backwards during scroll')
        scroll_seen = any(m in ('513', '518') for m in modes)
        time.sleep(settle)
        need(self.r(MODE) == '515', 'dynamic refresh did not restore Clear rest mode')
        activity_before = self.counters('before_activity')
        self.start('com.android.settings/.Settings$DisplaySettingsActivity')
        time.sleep((min(5000, int(props['activity_delay_ms'] or '300')) + 1000) / 1000)
        activity_after = self.counters('after_activity')
        self.note('mode_after_activity=' + self.r(MODE))
        need(activity_after['id'] >= activity_before['id'], 'E Ink power-session counter went backwards during activity')
        # Within a power session use a delta; in a newer session every completed
        # clear is new. Never subtract counters belonging to different sessions.
        baseline = activity_before['clear_done'] if activity_after['id'] == activity_before['id'] else 0
        completed = activity_after['clear_done'] - baseline
        self.note(f'power_session_activity={activity_before["id"]}->{activity_after["id"]}; new_clear_done={completed}')
        need(scroll_seen, 'E06 real scroll sequence produced no sampled fast mode; inspect timeline/event delivery')
        need(completed > 0, 'E06 activity produced no completed clear')
        self.record('PASS', 'E06 installed opt-ins enabled; real scroll fast mode and activity completed clear observed')

    def frontlight_publications(self, label, optional=False):
        raw = self.r('dumpsys color_display')
        lines = [line.strip() for line in raw.splitlines() if line.strip().startswith('EinkFrontlight:')]
        if not lines and optional:
            return None
        need(len(lines) == 1, 'E13 frontlight publication observer unavailable or ambiguous')
        match = re.fullmatch(r'EinkFrontlight: epoch=(\d+) warm_writes=(\d+) cool_writes=(\d+) '
                             r'warm_skips=(\d+) cool_skips=(\d+)', lines[0])
        need(match, 'E13 malformed frontlight publication observer')
        self.note(label + ' ' + lines[0])
        return dict(zip(('epoch', 'warm_writes', 'cool_writes', 'warm_skips', 'cool_skips'),
                        map(int, match.groups())))

    def frontlight_outputs(self):
        values = [self.r('getprop ' + key) for key in ('sys.linevibrator_open', 'sys.linevibrator_short')]
        need(all(re.fullmatch(r'[0-9]+', v) and int(v) <= 2047 for v in values),
             'E13 frontlight property values unavailable')
        return tuple(map(int, values))

    def frontlight_delta(self, before, after):
        need(before['epoch'] == after['epoch'], 'E13 publisher instance changed')
        need(all(after[k] >= before[k] for k in before if k != 'epoch'), 'E13 publication counter decreased')
        return {k: after[k] - before[k] for k in before if k != 'epoch'}

    def frontlight_dedupe(self):
        if self.frontlight_publications('initial', optional=True) is None:
            self.note('observer=unavailable; requires R14 ColorDisplayService publication-counter patch')
            self.record('BLOCKED', 'E13 no installed publication counter; compare-before-set remains source-only')
            return
        self.note('source=ColorDisplayService; counts successful property publications and identical-cache skips; '
                  'not vendor sysfs/HW acknowledgement; samples are settled, per service instance')
        # Keep the current brightness level. Save before any setting mutation;
        # reverse restoration puts auto mode/activation/timestamp back in order.
        for ns, key in (('system', 'screen_brightness_mode'),
                        ('secure', 'night_display_last_activated_time'), ('secure', 'night_display_activated'),
                        ('secure', 'night_display_auto_mode'), ('secure', 'eink_frontlight_enabled'),
                        ('secure', 'night_display_color_temperature')):
            self.save(ns, key)
        self.put('system', 'screen_brightness_mode', '0')
        self.put('secure', 'night_display_auto_mode', '0')
        self.put('secure', 'eink_frontlight_enabled', '1')
        time.sleep(1)
        if sum(self.frontlight_outputs()) == 0:
            self.record('BLOCKED', 'E13 needs retained nonzero brightness on awake display; no brightness level forced')
            return
        on = self.frontlight_publications('on_before_off')
        self.put('secure', 'eink_frontlight_enabled', '0')
        time.sleep(1)
        need(self.frontlight_outputs() == (0, 0), 'E13 explicit off did not publish zero outputs')
        off = self.frontlight_publications('off')
        delta = self.frontlight_delta(on, off)
        need(delta['warm_writes'] + delta['cool_writes'] > 0, 'E13 nonzero-to-off publication not counted')
        # Different normal NightDisplay settings cause genuine publisher calls.
        # With the shared light switch off both desired outputs remain zero.
        # A repeated settings put alone can be elided by SettingsProvider.
        for temp in ('2596', '4082', '3339'):
            previous_temp = self.get('secure', 'night_display_color_temperature')
            self.put('secure', 'night_display_color_temperature', temp)
            need(self.get('secure', 'night_display_color_temperature') == temp, 'E13 temperature setting readback failed')
            time.sleep(1)
            current = self.frontlight_publications('off_kelvin=' + temp)
            delta = self.frontlight_delta(off, current)
            need(delta['warm_writes'] == delta['cool_writes'] == 0, 'E13 identical zero outputs republished')
            if previous_temp != temp:
                need(delta['warm_skips'] > 0 and delta['cool_skips'] > 0,
                     'E13 setting change did not exercise both identical-value setters')
            need(self.frontlight_outputs() == (0, 0), 'E13 output changed while light disabled')
            off = current
        self.put('secure', 'eink_frontlight_enabled', '1')
        time.sleep(1)
        need(sum(self.frontlight_outputs()) > 0, 'E13 explicit enable did not restore retained nonzero output')
        enabled = self.frontlight_publications('enabled')
        delta = self.frontlight_delta(off, enabled)
        need(delta['warm_writes'] + delta['cool_writes'] > 0, 'E13 changed outputs were not counted as publications')
        self.record('PASS', 'E13 changed on/off outputs published; off-state temperature changes skipped both identical '
                    'outputs with zero extra property publications; not downstream sysfs/HW proof')

    def reader_power(self, *, began=None):
        raw = self.r('dumpsys power', timeout=3)
        self.note('power_eink_reader=' + json.dumps(self.private_tail(
            '\n'.join(line for line in raw.splitlines() if 'EinkReader' in line))))
        match = re.search(r'mWakefulness=(Awake|Asleep|Dozing)\b', raw)
        need(match, 'E10 power state unavailable')
        # Notifier also dumps acquisition/release history and its tag database.
        # A released reader lock remains there; only PMS's current list is held.
        locks = re.search(r'^Wake Locks: size=\d+\n(.*?)^Suspend Blockers: size=',
                          raw, re.MULTILINE | re.DOTALL)
        need(locks, 'E10 current wake lock list unavailable')
        held = "'EinkReaderKeyHandler'" in locks[1]
        if began is not None:
            self.note(f'reader_poll t_ms={round((time.monotonic() - began) * 1000)} '
                      f'wakefulness={match[1]} held={str(held).lower()}')
        return match[1], held

    def reader_focus(self, token):
        pattern = (r'mCurrentFocus=Window\{[^\n]*\borg\.a9\.readerfixture/'
                   r'(?:\.KeyCapture|org\.a9\.readerfixture\.KeyCapture)\}')
        focused = False
        for _ in range(10):
            # Android 17 prints mCurrentFocus in the full window dump, not in `windows`.
            if re.search(pattern, self.r('dumpsys window')):
                focused = True
                break
            time.sleep(0.5)
        need(focused, 'E10 silent key fixture is not focused')
        evidence = self.r('run-as ' + READER_PACKAGE + ' cat files/events.txt')
        need('ready=' + token + ' locked=0 awake=1' in evidence.splitlines()
             and 'focus=1' in evidence.splitlines(), 'E10 fixture must start awake and unlocked')

    def reader_evidence(self):
        lines = self.r('run-as ' + READER_PACKAGE + ' cat files/events.txt').splitlines()
        self.note('fixture_focus_events=' + json.dumps([line for line in lines if line.startswith('focus=')]))
        self.note('fixture_key_events=' + json.dumps([line for line in lines if line.startswith('key=')]))
        return lines

    def reader_pair(self, token, key, lines=None):
        # The app truncates its private file on each fresh Activity launch; a
        # per-stage token excludes a prior launch even if start returned early.
        expected = [f'key={key} action=0 repeat=0 canceled=0',
                    f'key={key} action=1 repeat=0 canceled=0']
        if lines is None:
            lines = self.reader_evidence()
        need('ready=' + token + ' locked=0 awake=1' in lines, 'E10 stale fixture evidence')
        keys = [line for line in lines if line.startswith('key=')]
        need(keys == expected, 'E10 focused fixture did not record exactly one expected DOWN/UP pair')

    def reader_stage(self, label, page, reader, off=False):
        self.note(f'stage={label} page={page} reader={reader} holds=0')
        for (ns, key), value in zip(READER_SETTINGS, (page, reader, 0)):
            self.put(ns, key, str(value))
            need(self.get(ns, key) == str(value), 'E10 option readback mismatch')
        self.r('am force-stop --user 0 ' + READER_PACKAGE)
        token = os.urandom(12).hex()
        self.start(READER_COMPONENT, '--es', 'token', token)
        self.reader_focus(token)
        if off:
            self.reader_asleep = True  # Also wake after a lost sleep reply.
            self.r('input keyevent KEYCODE_SLEEP')
            time.sleep(1)
            state, held = self.reader_power()
            need(state in ('Asleep', 'Dozing') and not held, 'E10 initial sleep not established')
        self.reader_down = True  # Retry UP during restoration after a lost transport.
        began = time.monotonic()
        self.r(READER_PRESS, timeout=5)
        self.reader_down = False
        lines = None
        if off:
            # Never send SLEEP here: the helper must end its own session.
            # A pass still requires observation <=5s from raw DOWN dispatch.
            # After failure, observe through 15s, even if it settles late.
            settled = False
            verdict_noted = False
            try:
                while True:
                    state, held = self.reader_power(began=began)
                    elapsed = time.monotonic() - began
                    if elapsed <= 5 and state in ('Asleep', 'Dozing') and not held:
                        settled = True
                        resleep_ms = round(elapsed * 1000)
                        self.note(f'reader_resleep_verdict=PASS t_ms={resleep_ms} deadline_ms=5000')
                        break
                    if elapsed >= 5 and not verdict_noted:
                        self.note(f'reader_resleep_verdict=FAIL t_ms={round(elapsed * 1000)} deadline_ms=5000')
                        verdict_noted = True
                    if elapsed >= 15:
                        break
                    time.sleep(min(0.5, 15 - elapsed))
            finally:
                # Save key evidence and filtered logs BEFORE the failing verdict
                # raises, while the fixture and helper state still exist.
                for diagnostic in ('fixture', 'logcat'):
                    try:
                        if diagnostic == 'fixture':
                            lines = self.reader_evidence()
                        else:
                            tail = self.r("logcat -d -s 'EinkReaderKeyHandler:*' 'WindowManager:*' | tail -n 40",
                                          timeout=3, label='E10 helper/window logcat tail')
                            self.note('reader_logcat_tail=' + json.dumps(self.private_tail(tail)))
                    except Interrupted:
                        raise
                    except Miss:
                        self.note('reader_diagnostic_unavailable=' + diagnostic)
            need(settled, 'E10 bounded resleep/helper lock release failed')
            leds = self.r(READER_LEDS).splitlines()
            need(leds == ['0'] * 2, 'E10 center frontlight LEDs are not dark')
            self.note('E10 resleep=' + state + ' helper_wakelock=false center_leds=0,0 elapsed_ms='
                      + str(resleep_ms))
        else:
            time.sleep(1)  # Let the asynchronous page pair reach the app.
            need(self.reader_power()[0] == 'Awake', 'E10 screen-on check lost interactive state')
        self.reader_pair(token, 93 if page else 25, lines)
        for stream in (1, 3, 5):
            need(re.search(r'-> 0$', self.r(f'cmd audio get-stream-volume {stream}')),
                 'E10 muted volume state changed')
        self.record('PASS', label)

    def reader_keys(self):
        # Discover the real, exact visible opt-in before enabling any settings.
        # Never dismiss keyguard or synthesize a volume key with adb input.
        self.start(PARTS)
        for attempt in range(6):
            root, raw = self.ui(READER_TITLE)
            matches = [n for n in root.iter('node') if n.get('package') == 'org.a9.parts'
                       and n.get('content-desc') == READER_TITLE and n.get('checkable') == 'true'
                       and n.get('class', '').endswith('.Switch') and n.get('enabled') == 'true']
            if len(matches) == 1 and matches[0].get('checked') in ('true', 'false'):
                self.ui_center(matches[0], raw)
                break
            if attempt < 5:
                self.r('input swipe 400 1200 400 500 350')
                time.sleep(0.5)
        else:
            self.note('node=/dev/input/event1; missing visible Parts title=' + READER_TITLE)
            self.record('BLOCKED', 'E10 visible Parts opt-in unavailable; no volume key injected')
            return
        self.note('visible_title=' + READER_TITLE + '; raw_volume_down=/dev/input/event1 scan=114')
        bundle = Path(os.environ.get('ACCEPT_READER_BUNDLE', '/home/user/A9-build/los24-reader-r26'))
        try:
            manifest = json.loads((bundle / 'manifest.json').read_text())
            need(manifest['files']['reader-fixture.apk'] == digest(bundle / 'reader-fixture.apk'),
                 'E10 reader fixture APK hash mismatch')
            for name in ('AndroidManifest.xml', 'KeyCapture.java'):
                need(manifest['sources'][name] == digest(Path(__file__).parent / 'reader_fixture' / name),
                     'E10 reader fixture source changed; rebuild bundle')
        except (OSError, KeyError, ValueError):
            raise Miss('E10 prepare the reader fixture bundle first') from None
        packages = self.r('pm list packages -u ' + READER_PACKAGE)
        need('package:' + READER_PACKAGE not in packages.splitlines(),
             'E10 reader fixture package already exists; preserve coordinator state')
        for ns, key in READER_SETTINGS:
            need(self.save(ns, key) in ('null', '0', '1'), 'E10 invalid saved reader option')
        self.reader_installed = True  # Own a possibly completed install after a lost reply.
        reply = self.adb('install', '--user', '0', '-t', bundle / 'reader-fixture.apk', timeout=60)
        need(reply.splitlines()[-1:] == ['Success'], 'E10 silent fixture installation failed')
        self.reader_stage('screen-on page=1: focused PAGE_DOWN down/up', 1, 0)
        self.reader_stage('screen-on page=0: normal VOLUME_DOWN down/up; silent lower only', 0, 0)
        self.reader_stage('E10 page=1 reader=1 holds=0: focused PAGE_DOWN down/up, bounded resleep, '
                          'dark center LEDs and no helper wakelock', 1, 1, off=True)

    def camera_idle(self):
        # CameraService::dump + CameraClientManager::toString, A17. Do not save
        # the full dump: client/event history may contain unrelated private data.
        raw = self.r('dumpsys media.camera', label='camera active-client check')
        return re.search(r'(?m)^Active Camera Clients:\s*\[\s*\]\s*Allowed user IDs:', raw) is not None

    def hardware(self):
        self.note('probe=org.a9.r20.ResidualProbe; no still/record/audio; private numerical results only')
        mode = 'gnss' if self.section == 'gnss_fix' else 'camera'
        seconds = 900 if mode == 'gnss' else 30
        bundle = Path(os.environ.get('ACCEPT_RESIDUAL_BUNDLE', '/home/user/A9-build/los24-residual-r23'))
        try:
            manifest = json.loads((bundle / 'manifest.json').read_text())
            need(manifest['source_sha256'] == digest(Path(__file__).with_name('ResidualProbe.java')),
                 'R23 probe source differs from bundle; prepare new bundle')
            need(digest(bundle / 'probe.jar') == manifest['files']['probe.jar'], 'R23 probe digest mismatch')
        except (OSError, ValueError, KeyError):
            raise Miss('prepare R23 residual bundle on host first; see accept-r23.md') from None
        launcher = self.r('if command -v su >/dev/null 2>&1; then echo su; else echo root-adbd; fi',
                          label='detect hardware probe launcher')
        need(launcher in ('su', 'root-adbd'), 'hardware probe launcher unavailable')
        self.note('launch=' + launcher + '; framework requests require UID/GID 1000')
        if mode == 'camera':
            if not self.camera_idle():
                self.record('BLOCKED', 'H08 camera already active or idle state unavailable; existing client preserved')
                return
        else:
            # GNSS fix may take 7.7 minutes on mainline. Keep this foreground
            # session awake using the stock timeout; restore the original value.
            self.save('system', 'screen_off_timeout')
            self.put('system', 'screen_off_timeout', '930000')
            original = self.r('cmd location is-location-enabled --user 0')
            need(original in ('true', 'false'), 'location enabled state unavailable')
            self.location_before = original
            if original == 'false':
                self.r('cmd location set-location-enabled true --user 0')
            need(self.r('cmd location is-location-enabled --user 0') == 'true', 'location enable did not settle')
        path = '/data/local/tmp/a9-r20-' + os.urandom(12).hex()
        self.r('umask 077; mkdir ' + path)
        self.remote = path
        self.hardware_mode = mode
        self.adb('push', bundle / 'probe.jar', path + '/probe.jar', label='push R23 probe.jar')
        self.r(f'test -s {path}/probe.jar && test -r {path}/probe.jar')
        self.r(f'chown 1000:1000 {path} {path}/probe.jar && chmod 400 {path}/probe.jar',
               label='private read-only probe owned by system UID')
        # Record app_process itself (exec keeps the shell PID) for exact, bounded
        # cancellation. Outer device timeout also survives a lost host connection.
        inner = f'export CLASSPATH={path}/probe.jar; echo $$ > {path}/owner.pid; exec app_process /system/bin org.a9.r20.ResidualProbe {mode} {path} {seconds}'
        # Without su the Java entry point drops root to system UID/GID before
        # systemContext/LocationManager/CameraManager; both paths assert identity.
        shell = 'su 1000 sh -c ' if launcher == 'su' else 'sh -c '
        command = f'CLASSPATH={path}/probe.jar timeout -k 2 {seconds + (30 if mode == "gnss" else 8)} ' + shell + shlex.quote(inner)
        raw, rc = self.hardware_launch(command, seconds + (40 if mode == "gnss" else 18))
        rows = [s[len('R23_RESULT '):] for s in raw.splitlines() if s.startswith('R23_RESULT ')]
        need(len(rows) == 1, 'R23 probe missing terminal result; timeout is not acceptance')
        try:
            result = json.loads(rows[0])
        except ValueError:
            raise Miss('R23 probe result malformed') from None
        common = {'mode', 'ok', 'closed', 'uid', 'gid', 'error', 'error_text'}
        allowed = (common | {'fix', 'fresh', 'foreground', 'elapsed_ms', 'satellites', 'used_in_fix', 'hal_ttff_ms', 'accuracy_m', 'satellites_max', 'status_callbacks', 'cn0_max_dbhz', 'ttff_ms', 'deadline'}
                   if mode == 'gnss' else common | {'torch_on', 'torch_off', 'preview_frames', 'af_before', 'af_after', 'af_changed', 'camera_inactive', 'session_closed', 'device_closed', 'session_cleanup', 'device_cleanup', 'reader_closed', 'torch_cleanup', 'worker_stopped', 'callbacks_removed'})
        need(type(result) is dict and set(result) <= allowed and result.get('mode') == mode,
             'R23 probe result schema/mode mismatch')
        for key in ('ok', 'closed'):
            need(type(result.get(key)) is bool, 'R23 probe missing terminal booleans')
        # Never log arbitrary stdout, coordinates, camera IDs or raw service dumps.
        evidence = {k: v for k, v in result.items() if k != 'error_text' and type(v) in (bool, int, float)}
        self.note('probe_rc=' + str(rc) + ' result=' + json.dumps(evidence, sort_keys=True))
        if type(result.get('error_text')) is str:
            self.note('probe_error=' + re.sub(r'[^A-Za-z0-9 ._:$()\[\]/=,-]', '?', result['error_text'])[:300])
        need(all(type(result.get(k)) is int and result[k] == 1000 for k in ('uid', 'gid')),
             'hardware probe system UID/GID missing or incorrect; rebuild probe bundle')
        if mode == 'gnss':
            for key, low, high in (('elapsed_ms', 0, 930000), ('satellites', 0, 256),
                                   ('satellites_max', 0, 256), ('status_callbacks', 0, 100000),
                                   ('used_in_fix', 0, 256), ('hal_ttff_ms', -1, 930000), ('ttff_ms', -1, 930000)):
                need(type(result.get(key)) is int and low <= result[key] <= high, 'invalid GNSS timing/satellite evidence')
            need(result['used_in_fix'] <= result['satellites'] <= result['satellites_max'], 'invalid satellite counts')
            need(type(result.get('cn0_max_dbhz')) in (float, int) and math.isfinite(result['cn0_max_dbhz'])
                 and 0 <= result['cn0_max_dbhz'] <= 100, 'invalid GNSS CN0 evidence')
            need(type(result.get('fix')) is bool and type(result.get('fresh')) is bool, 'GNSS fix status missing')
            if result.get('fix') is False:
                self.record('FAIL', 'H06 no fresh GPS fix; satellites_max=' + str(result['satellites_max'])
                            + ' cn0_max_dbhz=' + str(result['cn0_max_dbhz']) + ' ttff_ms=' + str(result['ttff_ms'])
                            + ' elapsed_ms=' + str(result['elapsed_ms']) + ' closed=' + str(result['closed']).lower()
                            + ('; internal deadline, cleanup unconfirmed' if result.get('deadline') is True else ''))
                return
            need(rc == 0 and result['ok'] and result['closed'], 'GNSS probe failed or cleanup incomplete')
            need(result.get('fresh') is True and result.get('foreground') is True, 'fresh GPS fix missing')
            need(result['ttff_ms'] >= 0 and result['satellites_max'] >= 1, 'GPS fix timing/satellites missing')
            need(type(result.get('accuracy_m')) in (float, int) and math.isfinite(result['accuracy_m'])
                 and result['accuracy_m'] > 0, 'GPS accuracy missing')
            self.record('PASS', 'H06 one fresh GPS fix; TTFF/satellites/CN0/accuracy logged; request and status callback stopped')
        else:
            need(rc == 0 and result['ok'] and result['closed'], 'R23 hardware probe failed or cleanup incomplete')
            need(all(result.get(k) is True for k in ('torch_on', 'torch_off', 'af_changed', 'camera_inactive',
                     'session_closed', 'device_closed', 'session_cleanup', 'device_cleanup', 'reader_closed',
                     'torch_cleanup', 'worker_stopped', 'callbacks_removed')),
                 'torch/AF/release callbacks incomplete')
            need(type(result.get('preview_frames')) is int and result['preview_frames'] >= 2,
                 'preview frames missing')
            need(all(type(result.get(k)) is int and 0 <= result[k] <= 6 for k in ('af_before', 'af_after'))
                 and result['af_before'] != result['af_after'], 'AF metadata transition missing')
            need(self.camera_idle(), 'camera client still active after release')
            self.record('PASS', 'H08 torch on/off callbacks and preview AF-state transition; camera inactive after release; no still/record/audio')

    def stop_hardware(self):
        if not self.remote or not getattr(self, 'hardware_mode', None):
            return
        path, mode = self.remote, self.hardware_mode
        # Only the recorded app_process with this invocation's unique argv path.
        # Do not kill global camera/GNSS services or another probe/session.
        cmd = (f'if test -s {path}/owner.pid; then p=$(cat {path}/owner.pid); '
               'case "$p" in ""|*[!0-9]*) exit 1;; esac; '
               'if test -d /proc/$p; then c=$(tr "\\000" " " < /proc/$p/cmdline) || exit 1; '
               f'case "$c" in *"org.a9.r20.ResidualProbe {mode} {path} {900 if mode == "gnss" else 30}"*) '
               'kill -TERM "$p"; i=0; while kill -0 "$p" 2>/dev/null && test "$i" -lt 30; do '
               'sleep 0.1; i=$((i+1)); done; '
               'if kill -0 "$p" 2>/dev/null; then kill -KILL "$p"; sleep 0.2; fi; '
               'kill -0 "$p" 2>/dev/null && exit 1;; esac; fi; fi; exit 0')
        self.r(cmd, label='stop exact owned R23 app_process', timeout=10)

    def hardware_launch(self, command, timeout):
        proc = subprocess.Popen(['adb', '-s', os.environ['A9_SERIAL'], 'shell', command],
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            stdout, stderr = proc.communicate(timeout=timeout)
            self.note('R23 launch rc=' + str(proc.returncode) + ' stderr_tail=' + json.dumps(self.private_tail(stderr)))
            return stdout.decode('utf-8', errors='replace').replace('\r', ''), proc.returncode
        except (Interrupted, subprocess.TimeoutExpired):
            # Parent waits until remote cancellation and host transport unwind.
            for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
                signal.signal(sig, signal.SIG_IGN)
            try:
                self.stop_hardware()
            finally:
                try:
                    proc.communicate(timeout=8)
                except subprocess.TimeoutExpired:
                    proc.kill(); proc.communicate()
            raise Miss('R23 probe interrupted or exceeded timeout; no hardware acceptance') from None

    def probe(self):
        self.note('probe=org.a9.r20.ResidualProbe; decoder-only; bundle validation starting')
        try:
            self.probe_once()
        finally:
            if self.section == 'clearkey_decrypt':
                self.probe_diagnostics()

    def probe_diagnostics(self):
        # Inventory and probe-related AVCs only. These read-only diagnostics
        # never change the section result or prevent owned-fixture cleanup.
        commands = (
            ('ClearKey binder HAL names', "service list | grep -iE 'clearkey|android.hardware.drm'"),
            ('ClearKey HIDL HAL names', "lshal --interface | grep -iE 'clearkey|android.hardware.drm'"),
            ('ClearKey DRM inventory', "dumpsys media.drm | grep -iE 'clearkey|ICryptoFactory|IDrmFactory'"),
            ('probe SELinux AVCs', "logcat -d -v brief | grep -iE 'avc:.*(app_process|a9-r20-|ResidualProbe|mediadrm|drmserver|clearkey)'"),
        )
        for label, command in commands:
            try:
                raw, rc = self.r(command, label=label, allow_failure=True)
                self.note(f'{label} stdout_tail=' + json.dumps(self.private_tail(raw)))
            except Interrupted:
                raise
            except Miss:
                self.note(label + ' unavailable; original section result retained')

    def probe_once(self):
        bundle = Path(os.environ.get('ACCEPT_RESIDUAL_BUNDLE', '/home/user/A9-build/los24-residual-r20'))
        try:
            manifest = json.loads((bundle / 'manifest.json').read_text())
            for name in ('probe.jar', 'avc.mp4', 'encrypted.mp4'):
                need(digest(bundle / name) == manifest['files'][name], 'residual bundle digest mismatch')
            need(manifest['source_sha256'] == digest(Path(__file__).with_name('ResidualProbe.java')), 'residual probe source differs from bundle')
            expected = manifest['clear_yuv_sha256']
            need(re.fullmatch(r'[0-9a-f]{64}', expected) and manifest['frames'] == 12, 'invalid residual fixture manifest')
        except (OSError, ValueError, KeyError):
            raise Miss('build residual probe bundle on host first; see accept-r20.md') from None
        token = os.urandom(12).hex()
        path = '/data/local/tmp/a9-r20-' + token
        self.r('umask 077; mkdir ' + path, label='create private /data/local/tmp probe directory')
        self.remote = path
        for name in ('probe.jar', 'avc.mp4', 'encrypted.mp4'):
            self.adb('push', bundle / name, path + '/' + name, label='push ' + name + ' to <probe_dir>')
            self.r(f'test -s {path}/{name} && test -r {path}/{name}', label='verify readable nonempty ' + name)
        # Device timeout terminates app_process, releases binder-owned codecs/DRM
        # sessions before the 25s adb timeout. No background device child survives.
        mode = 'decrypt' if self.section == 'clearkey_decrypt' else 'decode'
        raw, rc = self.r(f'CLASSPATH={path}/probe.jar timeout -k 2 18 app_process /system/bin org.a9.r20.ResidualProbe {mode} {path} {expected}',
                         label='CLASSPATH=<probe_dir>/probe.jar timeout -k 2 18 app_process /system/bin org.a9.r20.ResidualProbe ' + mode,
                         allow_failure=True)
        # Log messages may precede the single fixed JSON record. Never retain them.
        records = [line[len('R20_RESULT '):] for line in raw.splitlines() if line.startswith('R20_RESULT ')]
        need(len(records) == 1, 'residual probe did not return one result; inspect private section text')
        try:
            result = json.loads(records[0])
        except ValueError:
            raise Miss('malformed residual probe result') from None
        need(type(result) is dict and result.get('mode') == mode, 'residual probe result mode mismatch')
        allowed = {'mode', 'ok', 'frames', 'eos', 'named', 'sha256', 'expected_sha256', 'session', 'crypto', 'encrypted_samples', 'closed', 'error', 'error_text'}
        need(set(result) <= allowed, 'residual probe returned unknown fields')
        for key in ('ok', 'eos', 'named', 'closed'):
            need(type(result.get(key)) is bool, 'residual probe result missing boolean')
        need(type(result.get('frames')) is int and 0 <= result['frames'] <= 12, 'invalid residual frame count')
        # Emit only validated values, no arbitrary strings/error diagnostics.
        self.note(f"probe_rc={rc} frames={result['frames']} eos={result['eos']} named={result['named']} closed={result['closed']}")
        if type(result.get('error_text')) is str:
            import re as _re
            self.note('probe_error=' + _re.sub(r'[^A-Za-z0-9 ._:$()\[\]/=,-]', '?', result['error_text'])[:240])
        self.note(f"probe_session={result.get('session')} probe_crypto={result.get('crypto')}")
        need(rc == 0, 'residual probe returned nonzero; inspect private section text')
        need(result['ok'] and result['frames'] == 12 and result['eos'] and result['named'] and result['closed'], 'residual decode/decrypt failed or incomplete')
        if mode == 'decrypt':
            need(result.get('session') is True and result.get('crypto') is True
                 and type(result.get('encrypted_samples')) is int and result['encrypted_samples'] == 12,
                 'ClearKey session/MediaCrypto/encrypted-sample evidence missing')
            need(result.get('sha256') == expected and result.get('expected_sha256') == expected, 'ClearKey clear-output hash mismatch')
            self.note('clear_i420_sha256=' + expected)
            self.record('PASS', 'H19 known-key ClearKey/MediaCrypto decrypted 12 samples; canonical clear YUV hash matches host; session closed')
        else:
            self.record('PASS', 'H09 exact c2.v4l2.avc.decoder returned 12 frames and EOS; no surface/audio output')

    def restore(self):
        bad = False
        if getattr(self, 'hardware_mode', None):
            try:
                self.stop_hardware()
            except Miss:
                bad = True
            if self.hardware_mode == 'camera':
                try:
                    for attempt in range(5):
                        if self.camera_idle():
                            break
                        time.sleep(1)
                    else:
                        raise Miss('camera remained active')
                    self.note('cleanup_camera_clients=0')
                except Miss:
                    bad = True
        if hasattr(self, 'location_before'):
            try:
                self.r('cmd location set-location-enabled ' + self.location_before + ' --user 0')
                need(self.r('cmd location is-location-enabled --user 0') == self.location_before,
                     'location enable restoration mismatch')
            except Miss:
                bad = True
        if getattr(self, 'reader_down', False):
            try:
                self.r('set -e; ' + READER_RELEASE, label='release raw Volume Down')
            except Miss:
                bad = True
        if getattr(self, 'reader_asleep', False):
            try:
                self.r('input keyevent KEYCODE_WAKEUP')
                need(self.reader_power()[0] == 'Awake', 'E10 awake restoration failed')
            except Miss:
                bad = True
        if getattr(self, 'reader_installed', False):
            try:
                self.r('am force-stop --user 0 ' + READER_PACKAGE)
                reply = self.adb('uninstall', READER_PACKAGE)
                need(reply == 'Success', 'E10 fixture uninstall failed')
                need('package:' + READER_PACKAGE not in
                     self.r('pm list packages -u ' + READER_PACKAGE).splitlines(),
                     'E10 fixture package cleanup failed')
            except Miss:
                bad = True
        if self.moves:
            try:
                self.r('input motionevent UP 1 1')
            except Miss:
                bad = True
        # A failed reverse drag never prevents the other workspace/look/settings
        # cleanup. Keep evidence; never replace launcher databases to fake restore.
        for move in reversed(self.moves):
            for attempt in range(3):
                try:
                    self.look(move['on'])
                    # Lost drag reply can leave either original or edited state.
                    # Recheck before every retry; never reverse twice blindly.
                    try:
                        self.verify_move(move, False, quiet=True)
                    except Miss:
                        self.verify_move(move, True)
                        self.drag(move, reverse=True)
                        self.verify_move(move, False)
                    break
                except Miss:
                    self.note(f'workspace shortcut restoration retry={attempt + 1}')
                    if attempt == 2:
                        bad = True
                        self.note('workspace shortcut restoration failed; preserve evidence for coordinator')
                    else:
                        time.sleep(2)
        if self.initial_look is not None:
            try:
                self.look(self.initial_on)
                if self.initial_look == 'null':
                    self.r('settings --user 0 delete secure ' + LOOK)
                need(self.get('secure', LOOK) == self.initial_look, 'initial look restoration mismatch')
                self.check_crashes(self.launcher())
            except Miss:
                bad = True
        for ns, key, value in reversed(self.saved):
            try:
                if value == 'null':
                    self.r(f'settings --user 0 delete {ns} {key}')
                else:
                    self.put(ns, key, value)
            except Miss:
                bad = True
        time.sleep(2)
        for ns, key, value in self.saved:
            try:
                need(self.get(ns, key) == value, 'setting restoration mismatch')
            except Miss:
                bad = True
        if self.remote:
            try:
                # Exact files in this invocation's freshly created directory.
                self.r(f'rm -f {self.remote}/probe.jar {self.remote}/avc.mp4 {self.remote}/encrypted.mp4 {self.remote}/owner.pid && rmdir {self.remote}',
                       label='remove owned probe fixtures and directory')
            except Miss:
                bad = True
        if bad:
            self.record('FAIL', 'R20 restoration incomplete; coordinator must inspect evidence')
        else:
            self.record('INFO', 'R20 owned state restored; mute retained')

    def run(self):
        try:
            getattr(self, 'hardware' if self.section in ('gnss_fix', 'torch_af') else
                    'probe' if self.section in ('clearkey_decrypt', 'decode_frames') else self.section)()
        except Miss as error:
            self.record('FAIL', str(error))
        except Exception:
            self.record('FAIL', 'unexpected host error; section restored before continuing')
        finally:
            # A second signal must not interrupt restoration. Parent waits for us.
            for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
                signal.signal(sig, signal.SIG_IGN)
            try:
                self.restore()
            except Exception:
                self.record('FAIL', 'R20 restoration interrupted by host error; coordinator must inspect evidence')
        return int(self.failed)


def main():
    os.umask(0o077)
    def interrupted(signum, frame):
        raise Interrupted('section interrupted')
    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(sig, interrupted)
    return Residual(sys.argv[1], sys.argv[2]).run()


if __name__ == '__main__':
    sys.exit(main())
