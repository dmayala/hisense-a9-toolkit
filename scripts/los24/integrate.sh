#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Offline integration only: no repo sync, builds, phone tools or remote fetches.
# Python keeps the Git snapshots/rollback logic in this single entry point.
set -euo pipefail
exec python3 - "$@" <<'PY'
import argparse
import copy
import fcntl
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import tempfile


def git(repo, *args, check=True):
    result = subprocess.run(['git', '-C', str(repo), *map(str, args)],
                            text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if check and result.returncode:
        raise RuntimeError(f'git {" ".join(map(str, args))} in {repo}:\n{result.stderr.strip()}')
    return result.stdout.strip() if check else result


def revision(repo, ref='HEAD'):
    return git(repo, 'rev-parse', '--verify', f'{ref}^{{commit}}')


def branch(repo):
    result = git(repo, 'symbolic-ref', '-q', '--short', 'HEAD', check=False)
    if result.returncode not in (0, 1):
        raise RuntimeError(result.stderr)
    return result.stdout.strip() or None


def local_a9(repo):
    result = git(repo, 'rev-parse', '--verify', 'refs/heads/a9', check=False)
    return result.stdout.strip() if result.returncode == 0 else None


def clean(repo, removing=False):
    args = ['status', '--porcelain', '--untracked-files=all']
    if removing:
        args += ['--ignored=matching']
    if git(repo, *args):
        raise RuntimeError(f'{repo} has local changes/untracked files; preserve them before integration/undo')
    for marker in ('CHERRY_PICK_HEAD', 'MERGE_HEAD', 'rebase-merge', 'rebase-apply'):
        path = Path(git(repo, 'rev-parse', '--git-path', marker))
        if not path.is_absolute():
            path = repo / path
        if path.exists():
            raise RuntimeError(f'{repo} has an unfinished Git operation')


def snapshot(repo):
    if not repo.exists():
        return None
    if repo.is_symlink() or Path(git(repo, 'rev-parse', '--show-toplevel')).resolve() != repo:
        raise RuntimeError(f'{repo} must be its own nonsymlink Git checkout')
    clean(repo)
    return {'head': revision(repo), 'branch': branch(repo)}


class OwnerMarker:
    """Use the build team's existing text owner marker; never acquire/delete it."""
    def __init__(self, root, owner):
        self.path = root / '.build-lock'
        self.owner = owner
        self.identity = None
        self.check()

    def check(self):
        if self.path.is_symlink() or not self.path.is_file():
            raise RuntimeError('build owner must already hold the .build-lock marker')
        stat = self.path.stat()
        identity = (stat.st_dev, stat.st_ino)
        if self.path.read_text().strip() != self.owner:
            raise RuntimeError('.build-lock belongs to another owner; integration refused')
        if self.identity is not None and self.identity != identity:
            raise RuntimeError('.build-lock was replaced during integration')
        self.identity = identity


def save(path, state):
    temporary = path.with_suffix('.tmp')
    with temporary.open('w') as stream:
        json.dump(state, stream, indent=2)
        stream.write('\n')
        stream.flush()
        os.fsync(stream.fileno())
    temporary.replace(path)


def validate_managed(root, state):
    for key, item in state['repos'].items():
        path = root / item['relative']
        if not path.exists():
            if item['original'] is not None:
                raise RuntimeError(f'original checkout disappeared: {path}')
            if state['phase'] == 'ready' and item['allowed_heads']:
                raise RuntimeError(f'managed checkout disappeared: {path}')
            continue
        if item['original'] is None:
            common = Path(git(path, 'rev-parse', '--path-format=absolute', '--git-common-dir'))
            source_common = Path(git(item['source'], 'rev-parse', '--path-format=absolute', '--git-common-dir'))
            if common.resolve() != source_common.resolve():
                raise RuntimeError(f'{path} is no longer our source-linked worktree')
        clean(path, removing=item['original'] is None)
        if revision(path) not in item['allowed_heads']:
            raise RuntimeError(f'{path} changed outside this integration; refusing to discard commits')
        allowed_branches = {None}
        if item['original']:
            allowed_branches.add(item['original']['branch'])
        if key in ('framework', 'overlays'):
            allowed_branches.add('a9')
        if branch(path) not in allowed_branches:
            raise RuntimeError(f'{path} switched to an unrelated branch')
        if item['original'] and item['original']['branch']:
            original = item['original']
            if revision(path, 'refs/heads/' + original['branch']) != original['head']:
                raise RuntimeError(f'original branch changed externally in {path}')
    for key in ('framework', 'overlays'):
        if key not in state['repos']:  # Older journals can still be undone.
            continue
        path = root / state['repos'][key]['relative']
        worktree_path = None
        for line in git(path, 'worktree', 'list', '--porcelain').splitlines():
            if line.startswith('worktree '):
                worktree_path = Path(line[9:]).resolve()
            elif line == 'branch refs/heads/a9' and worktree_path != path:
                raise RuntimeError(f'{key}: local a9 branch is in use by another worktree')
        current = local_a9(path)
        if current is not None and current not in state['a9_allowed'][key]:
            raise RuntimeError(f'{key}: local a9 branch changed externally')


def restore(root, state, marker):
    # Check ALL paths before the first restoration; never reset/clean an unknown tree.
    validate_managed(root, state)
    for key in ('overlays', 'framework', 'app', 'device'):
        if key not in state['repos']:
            continue
        marker.check()
        item = state['repos'][key]
        path = root / item['relative']
        original = item['original']
        if original is None:
            if path.exists():
                # Only clean, script-created detached worktrees are removed.
                git(item['source'], 'worktree', 'remove', path)
        else:
            git(path, 'switch', '--detach', original['head'])
            if original['branch']:
                git(path, 'switch', original['branch'])
    for key in ('framework', 'overlays'):
        if key not in state['repos']:
            continue
        path = root / state['repos'][key]['relative']
        current = local_a9(path)
        if current:
            # These branches were absent initially and are ours to remove.
            git(path, 'update-ref', '-d', 'refs/heads/a9', current)


def module_check(root):
    requested = set()
    unresolved = []
    device = root / 'device/hisense/hlte556n'
    for relative in ('gsi/payload.mk', 'parts/parts.mk', 'overlay-eink/eink-look.mk'):
        path = device / relative
        if not path.exists():
            if relative == 'gsi/payload.mk':
                raise RuntimeError('selected device branch has no gsi/payload.mk')
            print(f'Module check: optional {relative} not present')
            continue
        text = re.sub(r'\\\s*\n', ' ', path.read_text())
        for line in text.splitlines():
            line = line.split('#', 1)[0]
            match = re.match(r'\s*PRODUCT_PACKAGES(?:_DEBUG|_ENG)?\s*(?:\+=|:=|=)\s*(.*)', line)
            if match:
                for token in match[1].split():
                    if re.fullmatch(r'[A-Za-z0-9_.+@-]+', token):
                        requested.add(token)
                    else:
                        unresolved.append(token)
    defined = set()
    # Scope is static name existence, not Soong namespace/dependency/build validation.
    for directory, dirs, files in os.walk(root):
        dirs[:] = [name for name in dirs if name not in ('.git', '.repo', 'out')
                   and not name.startswith('.a9-los24-')
                   and not (Path(directory) / name).is_symlink()]
        for name in ('Android.bp', 'Android.mk'):
            if name not in files:
                continue
            path = Path(directory) / name
            if path.is_symlink():
                continue
            text = path.read_text(errors='replace')
            text = re.sub(r'/\*.*?\*/', '', text, flags=re.S)
            text = re.sub(r'(?m)^\s*(?://|#).*$', '', text)
            if name == 'Android.bp':
                defined.update(re.findall(r'\bname\s*:\s*"([^"\n]+)"', text))
            else:
                defined.update(re.findall(r'(?m)^\s*LOCAL_(?:MODULE|PACKAGE_NAME)\s*:?=\s*([A-Za-z0-9_.+@-]+)\s*(?:#.*)?$', text))
    missing = sorted(requested - defined)
    print(f'Module check: {len(requested)} requested names; {len(requested) - len(missing)} found')
    for name in missing:
        print('MISSING MODULE: ' + name)
    for token in unresolved:
        print('UNRESOLVED MODULE EXPRESSION: ' + token)
    return not missing and not unresolved


def prepare_series(root, relative, label, source, base, head, original, marker):
    framework = root / relative
    marker.check()
    git(framework, 'fetch', '--no-tags', source, head)
    if git(framework, 'merge-base', '--is-ancestor', base, head, check=False).returncode:
        raise RuntimeError(f'{label} base is not an ancestor of the selected source head')
    if git(framework, 'rev-list', '--merges', f'{base}..{head}'):
        raise RuntimeError(f'{label} series contains merges; provide a linear series')
    commits = git(framework, 'rev-list', '--reverse', f'{base}..{head}').splitlines()
    # Prepare off to the side: a cherry-pick conflict never edits the live checkout.
    with tempfile.TemporaryDirectory(prefix='.a9-los24-stage-', dir=root) as temporary:
        stage = Path(temporary) / label
        git(framework, 'worktree', 'add', '--detach', stage, original)
        try:
            if commits:
                result = git(stage, '-c', 'commit.gpgsign=false',
                             '-c', 'user.name=A9 LOS24 integration',
                             '-c', 'user.email=noreply@openai.com',
                             'cherry-pick', *commits, check=False)
                if result.returncode:
                    git(stage, 'cherry-pick', '--abort')
                    raise RuntimeError(f'{label} cherry-pick conflict/failure; original checkouts untouched:\n'
                                       + result.stderr.strip())
            return revision(stage)
        finally:
            git(framework, 'worktree', 'remove', stage)


def main():
    parser = argparse.ArgumentParser(description='Offline A9 GSI source integration; caller must hold the build lock.')
    parser.add_argument('device_branch', nargs='?', default='integ')
    parser.add_argument('--undo', action='store_true')
    parser.add_argument('--root', type=Path, default=Path('/share/build/los24'))
    parser.add_argument('--lock-owner', required=True, help='exact owner text already in ROOT/.build-lock')
    parser.add_argument('--device-source', type=Path, default=Path('/home/user/A9-wt/los24-device'))
    parser.add_argument('--app-source', type=Path, default=Path('/home/user/A9-wt/a9service-los24'))
    parser.add_argument('--framework-source', type=Path, default=Path('/share/build/wt/frameworks-base'))
    parser.add_argument('--framework-branch', default='a9-base')
    parser.add_argument('--overlays-source', type=Path, default=Path('/share/build/wt/overlays-lineage'))
    parser.add_argument('--overlays-branch', default='a9-fonts')
    parser.add_argument('--overlays-base', default='9e5784b30e406feca0b424ce2adda39adacc1612')
    parser.add_argument('--framework-base', default='0b34e53c69506f609a4495f1a18e2a3c1d2d2256')
    args = parser.parse_args()
    root = args.root.resolve(strict=True)
    marker = OwnerMarker(root, args.lock_owner)
    # Serialize this script's own journal without taking over the build owner's lock.
    transaction_lock = (root / '.a9-los24-integration.lock').open('a')
    try:
        fcntl.flock(transaction_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise RuntimeError('another source integration/undo is already running')
    state_path = root / '.a9-los24-integration.json'
    state = json.loads(state_path.read_text()) if state_path.exists() else None
    if state and (state.get('version') not in (1, 2) or state.get('root') != str(root)):
        raise RuntimeError('integration state does not belong to this root/version')
    if state and state['version'] == 1:
        # Backward-compatible --undo for a running first-image integration.
        # Never extend its managed set until its original journal is restored.
        state['a9_allowed'] = {'framework': state['a9_allowed']}
        state['version'] = 2
    if args.undo:
        if state is None:
            print('Nothing to undo; no integration state exists')
            return 0
        # Journal restoration too, so a failed/interrupted undo can be resumed.
        state['phase'] = 'restoring'
        for item in state['repos'].values():
            if item['original']:
                item['allowed_heads'] = list(set(item['allowed_heads'] + [item['original']['head']]))
        validate_managed(root, state)
        marker.check()
        save(state_path, state)
        restore(root, state, marker)
        state_path.unlink()
        print('Restored original repo checkouts; removed script-created worktrees and local a9 branches')
        for key, item in state['repos'].items():
            print(key + ': ' + (item['original']['head'] if item['original'] else 'absent (as originally)'))
        return 0
    sources = {'device': args.device_source.resolve(strict=True),
               'app': args.app_source.resolve(strict=True),
               'framework': args.framework_source.resolve(strict=True),
               'overlays': args.overlays_source.resolve(strict=True)}
    relative = {'device': 'device/hisense/hlte556n', 'app': 'packages/apps/A9Service', 'framework': 'frameworks/base',
                'overlays': 'packages/overlays/Lineage'}
    for key, source in sources.items():
        if source == root / relative[key]:
            raise RuntimeError('source and target checkout must be separate')
    if state:
        if set(state['repos']) != set(relative):
            raise RuntimeError('managed repository set changed; run --undo before adding the font repository')
        if state['phase'] != 'ready':
            raise RuntimeError('interrupted integration recorded; run --undo before retrying')
        validate_managed(root, state)
        if any(str(sources[key]) != item['source'] for key, item in state['repos'].items()):
            raise RuntimeError('source paths changed; undo before selecting different source repositories')
    else:
        repos = {}
        for key, rel in relative.items():
            original = snapshot(root / rel)
            if key in ('framework', 'overlays') and original is None:
                raise RuntimeError(f'ROOT/{rel} must already be a repo checkout')
            if key in ('framework', 'overlays') and original['branch'] == 'a9':
                raise RuntimeError('preexisting a9 branch is not owned by this script')
            repos[key] = {'relative': rel, 'source': str(sources[key]), 'original': original,
                          'allowed_heads': [original['head']] if original else []}
        for key in ('framework', 'overlays'):
            if local_a9(root / relative[key]):
                raise RuntimeError(f'{key}: preexisting a9 branch is not owned by this script')
        state = {'version': 2, 'root': str(root), 'phase': 'ready', 'repos': repos,
                 'a9_allowed': {'framework': [], 'overlays': []}}
    heads = {'device': revision(sources['device'], 'refs/heads/' + args.device_branch),
             'app': revision(sources['app'], 'refs/heads/los24-module'),
             'framework': revision(sources['framework'], 'refs/heads/' + args.framework_branch),
             'overlays': revision(sources['overlays'], 'refs/heads/' + args.overlays_branch)}
    bases = {'framework': revision(sources['framework'], args.framework_base),
             'overlays': revision(sources['overlays'], args.overlays_base)}
    selection = {'heads': heads, 'bases': bases, 'device_branch': args.device_branch}
    if state.get('selection') == selection:
        print('Already integrated at these source revisions')
        success = module_check(root)
    else:
        previous_selection = state.get('selection', {})
        candidates = {}
        for key in ('framework', 'overlays'):
            if (previous_selection.get('bases', {}).get(key) == bases[key]
                    and previous_selection.get('heads', {}).get(key) == heads[key]):
                candidates[key] = state['repos'][key]['allowed_heads'][0]
            else:
                candidates[key] = prepare_series(
                    root, relative[key], key, sources[key], bases[key], heads[key],
                    state['repos'][key]['original']['head'], marker)
        planned = copy.deepcopy(state)
        planned['phase'] = 'applying'
        planned['selection'] = selection
        desired = {**heads, **candidates}
        for key, head in desired.items():
            planned['repos'][key]['allowed_heads'] = list(set(planned['repos'][key]['allowed_heads'] + [head]))
        for key, candidate in candidates.items():
            planned['a9_allowed'][key] = list(set(planned['a9_allowed'][key] + [candidate]))
        marker.check()
        save(state_path, planned)
        try:
            for key in ('device', 'app'):
                marker.check()
                path = root / relative[key]
                if not path.exists():
                    path.parent.mkdir(parents=True, exist_ok=True)
                    git(sources[key], 'worktree', 'add', '--detach', path, desired[key])
                else:
                    git(path, 'fetch', '--no-tags', sources[key], desired[key])
                    git(path, 'switch', '--detach', desired[key])
            for key, candidate in candidates.items():
                marker.check()
                path = root / relative[key]
                previous = local_a9(path)
                git(path, 'switch', '--detach', revision(path))
                git(path, 'update-ref', 'refs/heads/a9', candidate, previous or '0' * 40)
                git(path, 'switch', 'a9')
            planned['phase'] = 'ready'
            for key, head in desired.items():
                planned['repos'][key]['allowed_heads'] = [head]
            planned['a9_allowed'] = {key: [head] for key, head in candidates.items()}
            save(state_path, planned)
        except BaseException:
            # Roll back to original repo state; the durable applying journal also
            # permits an explicit --undo after SIGKILL or uncertain cleanup.
            try:
                restore(root, planned, marker)
                state_path.unlink()
            except BaseException as cleanup:
                print(f'Automatic rollback incomplete: {cleanup}; preserve state and use --undo', file=sys.stderr)
            raise
        state = planned
        success = module_check(root)
    for key, item in state['repos'].items():
        path = root / item['relative']
        print(f'{key}: {revision(path)} ({branch(path) or "detached"})')
    marker.check()
    print('Source revisions: ' + json.dumps(heads, sort_keys=True))
    print('Static module-name check only; no build/lunch/namespace/dependency validation performed')
    return 0 if success else 2


if __name__ == '__main__':
    signal.signal(signal.SIGTERM, lambda signum, frame: (_ for _ in ()).throw(KeyboardInterrupt()))
    try:
        sys.exit(main())
    except (OSError, RuntimeError, ValueError, KeyboardInterrupt) as error:
        print('Integration refused/failed: ' + str(error), file=sys.stderr)
        sys.exit(1)
PY
