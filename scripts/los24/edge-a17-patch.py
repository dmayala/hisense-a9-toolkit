#!/usr/bin/env python3
"""Patch an apktool decode of the pinned A16 Edge APK; no device operations."""
import argparse
import difflib
import json
import re
from pathlib import Path


def register_errors(root):
    errors = []
    methods = 0
    for p in root.rglob('*.smali'):
        for m in re.finditer(r'^\.method ([^\n]+)\n(.*?)^\.end method', p.read_text(), re.M | re.S):
            decl, body = m.groups()
            reg = re.search(r'\.(locals|registers) (\d+)', body)
            if not reg:
                continue
            methods += 1
            args = re.search(r'\((.*?)\)', decl)[1]
            words = sum(2 if t in ('J', 'D') else 1 for t in
                        re.findall(r'\[*L[^;]+;|\[*[ZBCSIFJD]', args))
            words += 0 if 'static ' in decl else 1
            total = int(reg[2]) + (words if reg[1] == 'locals' else 0)
            for line in body.splitlines():
                line = re.sub(r'"(?:[^"\\]|\\.)*"', '', line).split('#')[0]
                for kind, n in re.findall(r'(?<![\w/$;>])([pv])(\d+)(?=[\s,}]|$)', line):
                    if int(n) >= (words if kind == 'p' else total):
                        errors.append(dict(file=str(p.relative_to(root)), method=decl,
                                           instruction=line.strip(), total=total, parameters=words))
    return dict(methods=methods, errors=errors)


def patch(root, output):
    output.mkdir(parents=True, exist_ok=True)
    before = register_errors(root)
    (output / 'registers-before.json').write_text(json.dumps(before, indent=2) + '\n')
    changes = []
    path = root / 'com/jozein/xedgepro/xposed/e.smali'
    old = path.read_text()
    start = old.index('.method f()[I\n')
    end = old.index('.end method', start) + len('.end method')
    # Edge's volume UI knows exactly the ten legacy streams (f.q0.A).
    # Use the service API: it handles SparseIntArray lookup AND A17 SCO -> voice.
    # This avoids exposing the new sparse storage representation to Edge.
    replacement = '''.method f()[I
    .locals 7

    :try_start_0
    sget v0, Landroid/os/Build$VERSION;->SDK_INT:I
    const/16 v1, 0x25
    if-lt v0, v1, :legacy

    iget-object v0, p0, Lcom/jozein/xedgepro/xposed/e;->d:Ljava/lang/Object;
    const-string v1, "getStreamTypeAlias"
    const/16 v2, 0xa
    new-array v2, v2, [I
    const/4 v3, 0x0
    const/4 v4, 0x1
    new-array v4, v4, [Ljava/lang/Object;

    :alias_loop
    invoke-static {v3}, Ljava/lang/Integer;->valueOf(I)Ljava/lang/Integer;
    move-result-object v5
    const/4 v6, 0x0
    aput-object v5, v4, v6
    invoke-static {v0, v1, v4}, Lde/robv/android/xposed/XposedHelpers;->callMethod(Ljava/lang/Object;Ljava/lang/String;[Ljava/lang/Object;)Ljava/lang/Object;
    move-result-object v5
    check-cast v5, Ljava/lang/Integer;
    invoke-virtual {v5}, Ljava/lang/Integer;->intValue()I
    move-result v5
    aput v5, v2, v3
    add-int/lit8 v3, v3, 0x1
    array-length v5, v2
    if-lt v3, v5, :alias_loop
    return-object v2

    :legacy
    iget-object v0, p0, Lcom/jozein/xedgepro/xposed/e;->d:Ljava/lang/Object;
    const-string v1, "mStreamVolumeAlias"
    invoke-static {v0, v1}, Lde/robv/android/xposed/XposedHelpers;->getObjectField(Ljava/lang/Object;Ljava/lang/String;)Ljava/lang/Object;
    move-result-object v0
    check-cast v0, [I
    :try_end_0
    .catchall {:try_start_0 .. :try_end_0} :catchall_0
    return-object v0

    :catchall_0
    move-exception v0
    invoke-static {v0}, Lf/v;->d(Ljava/lang/Throwable;)V
    const/4 v0, 0x0
    return-object v0
.end method'''
    new = old[:start] + replacement + old[end:]
    changes.append((path, old, new))
    path = root / 'f/z$i.smali'
    old = path.read_text()
    assert old.count('move-object v9, p3') == 1
    new = old.replace('move-object v9, p3', 'move-object v9, v3')
    changes.append((path, old, new))
    diff = ''
    for path, old, new in changes:
        rel = str(path.relative_to(root.parent))
        diff += ''.join(difflib.unified_diff(old.splitlines(True), new.splitlines(True),
                                           fromfile='a/' + rel, tofile='b/' + rel))
        path.write_text(new)
    (output / 'edge-a17.patch').write_text(diff)
    after = register_errors(root)
    (output / 'registers-after.json').write_text(json.dumps(after, indent=2) + '\n')
    assert not after['errors'], after['errors']
    print(json.dumps(dict(before=before, after=after), indent=2))


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('smali', type=Path)
    ap.add_argument('evidence', type=Path)
    ap.add_argument('--check-only', action='store_true')
    args = ap.parse_args()
    if args.check_only:
        result = register_errors(args.smali)
        print(json.dumps(result, indent=2))
        raise SystemExit(bool(result['errors']))
    patch(args.smali, args.evidence)
