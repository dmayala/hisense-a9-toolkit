#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Coordinator-only batch3 native source build; default checks never take a lock.

Plan extends the batch2 site contract with batch2_runner(_sha256), stage_inputs,
stage_files (device-relative), overlay_files (LOS-root-relative), outputs[34],
abi, and optional libcamera_base exact FOSS sibling selection. No image creation.
Only --execute may mutate the shared sources or start the owned local container.
"""
import argparse
import fcntl
import gzip
import hashlib
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import shlex
import shutil
import signal
import subprocess as sp
import sys
import tarfile
import zipfile
sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
SIGNALS = (signal.SIGTERM, signal.SIGINT, signal.SIGHUP)
CONFIGSTORE = 'hardware/interfaces/configstore'


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def load(path):
    return json.loads(Path(path).read_text())


def save(path, value):
    Path(path).write_text(json.dumps(value, indent=2) + '\n')


def relative(value):
    path = PurePosixPath(value)
    if not value or path.is_absolute() or any(x in ('', '.', '..') for x in value.split('/')):
        raise ValueError('unsafe source/output path: ' + value)
    return value


def stage_digest(files):
    return hashlib.sha256(json.dumps(files, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def pinned_module(path, digest, name):
    if sha(path) != digest:
        raise ValueError('import hash differs: ' + str(path))
    spec = importlib.util.spec_from_file_location(name, path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


def helper(p, relative_path, name):
    path = str(HERE / relative_path)
    if path not in p['controls']:
        raise ValueError('helper absent from pinned controls: ' + relative_path)
    return pinned_module(path, p['controls'][path], name)


def present(path):
    return path.exists() or path.is_symlink()


def directory_files(root):
    result = {}
    if root.is_symlink() or not root.is_dir():
        raise ValueError('regular owned source directory required')
    for path in sorted(root.rglob('*')):
        if path.is_symlink():
            raise ValueError('symlink in owned source overlay')
        if path.is_file():
            result[path.relative_to(root).as_posix()] = sha(path)
        elif not path.is_dir():
            raise ValueError('special file in owned source overlay')
    return result


class DirectoryOverlay:
    """DeviceSwap-style owned directory rename, including an originally absent path.

    Identity and exact source-file journals survive a partial install. Uncertainty
    refuses restoration and therefore retains the existing build-owner marker.
    """
    def __init__(self, target, snapshot, backup, journal, no_signals):
        self.target, self.snapshot, self.backup = map(Path, (target, snapshot, backup))
        self.journal = Path(journal)
        self.no_signals = no_signals
        self.original = self.selected = None
        self.before = self.after = None
        self.backed_up = self.installed = self.started = False

    @staticmethod
    def identity(path):
        stat = path.lstat()
        return [stat.st_dev, stat.st_ino]

    def record(self, state):
        save(self.journal, dict(state=state, target=str(self.target), snapshot=str(self.snapshot),
                               backup=str(self.backup), original=self.original, selected=self.selected,
                               original_files=self.before, selected_files=self.after,
                               backed_up=self.backed_up, installed=self.installed))

    def install(self):
        if present(self.backup) or self.target.is_symlink():
            raise RuntimeError('overlay backup not fresh or target symlink')
        self.after = directory_files(self.snapshot)
        self.selected = self.identity(self.snapshot)
        if present(self.target):
            self.before = directory_files(self.target)
            self.original = self.identity(self.target)
        with self.no_signals():
            self.started = True
            self.record('INSTALLING')
            if self.original is not None:
                self.target.rename(self.backup)
                self.backed_up = True
                self.record('BACKED_UP')
            self.snapshot.rename(self.target)
            self.installed = True
            self.record('INSTALLED')

    def restore(self):
        if not self.started:
            return
        with self.no_signals():
            if self.original is not None:
                if not self.backed_up:
                    if not present(self.target) or self.identity(self.target) != self.original or directory_files(self.target) != self.before or not present(self.snapshot) or self.identity(self.snapshot) != self.selected:
                        raise RuntimeError('partial overlay identity uncertain; retain owner')
                    self.started = False
                    self.record('RESTORED')
                    return
                if not present(self.backup) or self.backup.is_symlink() or self.identity(self.backup) != self.original or directory_files(self.backup) != self.before:
                    raise RuntimeError('original overlay backup identity/content changed; retain owner')
            if present(self.target):
                if self.target.is_symlink() or self.identity(self.target) != self.selected or directory_files(self.target) != self.after or present(self.snapshot):
                    raise RuntimeError('installed overlay identity/content changed; retain owner')
                self.target.rename(self.snapshot)
            elif self.installed:
                raise RuntimeError('installed overlay disappeared; retain owner')
            if self.original is not None:
                self.backup.rename(self.target)
                if self.identity(self.target) != self.original:
                    raise RuntimeError('overlay restore identity differs; retain owner')
            self.backed_up = self.installed = self.started = False
            self.record('RESTORED')


class InterfacePatch:
    """Own one declared project source file, restoring known selected bytes."""
    def __init__(self,root,spec,journal,no_signals):
        self.root=Path(root);self.spec=spec;self.journal=Path(journal);self.no_signals=no_signals
        self.relative=relative(spec.get('relative','hardware/interfaces/current.txt'))
        self.project=relative(spec.get('project','hardware/interfaces'))
        if not self.relative.startswith(self.project+'/'):
            raise ValueError('declared source patch file outside selected project')
        self.project_path=self.root/self.project
        self.project_relative=self.relative[len(self.project)+1:]
        self.path=self.root/self.relative;self.before=None;self.selected=None;self.started=False
    def audit(self):
        if self.project_path.is_symlink() or not self.project_path.resolve().is_relative_to(self.root.resolve()) or not self.path.resolve().is_relative_to(self.project_path.resolve()):
            raise ValueError('declared source patch project/file escapes source root')
        if sha(self.spec['path'])!=self.spec['sha256']:
            raise ValueError('owned source patch content changed')
        metadata=(b'old mode ',b'new mode ',b'new file mode ',b'deleted file mode ',b'rename from ',b'rename to ',b'copy from ',b'copy to ')
        if any(line.startswith(metadata) for line in Path(self.spec['path']).read_bytes().splitlines()):
            raise ValueError('owned source patches must edit existing file contents only')
        # NUL-delimited numstat refuses renames/binary paths and hidden second
        # files, including mode-only changes to another source file.
        output=sp.check_output(['git','-C',str(self.project_path),'apply','--numstat','-z',self.spec['path']])
        rows=output.split(b'\0')
        if not rows or rows[-1]!=b'' or len(rows)!=2:
            raise ValueError('source patch must modify exactly one declared file')
        columns=rows[0].split(b'\t')
        if len(columns)!=3 or not columns[0].isdigit() or not columns[1].isdigit() or columns[2]!=self.project_relative.encode():
            raise ValueError('source patch numstat differs from declared project file')
        return self.relative
    def apply(self):
        spec=self.spec
        self.audit()
        if self.path.is_symlink() or not self.path.is_file() or sha(self.path)!=spec['before_sha256'] or sha(spec['path'])!=spec['sha256']:
            raise ValueError('owned source-file patch source differs')
        self.before=self.path.read_bytes()
        sp.run(['git','-C',str(self.project_path),'apply','--check',spec['path']],check=True,capture_output=True)
        with self.no_signals():
            self.started=True
            save(self.journal,{'state':'APPLYING','path':str(self.path),'before_sha256':spec['before_sha256'],'after_sha256':spec['after_sha256']})
            sp.run(['git','-C',str(self.project_path),'apply',spec['path']],check=True,capture_output=True)
            if self.path.is_symlink() or sha(self.path)!=spec['after_sha256']:
                raise RuntimeError('owned source-file patch output differs; retain owner')
            self.selected=DirectoryOverlay.identity(self.path)
            save(self.journal,{'state':'APPLIED','path':str(self.path),'selected_identity':self.selected,'sha256':spec['after_sha256']})
    def restore(self):
        if not self.started:
            return
        with self.no_signals():
            if self.path.is_symlink() or not self.path.is_file():
                raise RuntimeError('source-file patch source identity changed; retain owner')
            current=sha(self.path)
            if current==self.spec['before_sha256'] and self.selected is None:
                self.started=False
                save(self.journal,{'state':'RESTORED','sha256':current})
                return
            if current!=self.spec['after_sha256'] or (self.selected is not None and DirectoryOverlay.identity(self.path)!=self.selected):
                raise RuntimeError('source-file patch selected bytes/identity changed; retain owner')
            selected=DirectoryOverlay.identity(self.path)
            self.path.write_bytes(self.before)
            if DirectoryOverlay.identity(self.path)!=selected or sha(self.path)!=self.spec['before_sha256']:
                raise RuntimeError('source-file patch restoration differs; retain owner')
            self.started=False
            save(self.journal,{'state':'RESTORED','sha256':self.spec['before_sha256']})


def source_patch_hashes(p):
    """Audit finite source patch scope and controls before staging or mutation."""
    selected={}
    for index,spec in enumerate(p.get('source_file_patches',[])):
        if any(key not in spec for key in ('relative','project','path','sha256','before_sha256','after_sha256')):
            raise ValueError('complete finite source-file patch specification required')
        name=relative(spec['relative'])
        if name in selected or name=='hardware/interfaces/current.txt' and p.get('interface_patch'):
            raise ValueError('duplicate source-file patch ownership')
        if p['controls'].get(spec['path'])!=spec['sha256'] or sha(spec['path'])!=spec['sha256']:
            raise ValueError('source-file patch absent from frozen controls')
        for key in ('before_sha256','after_sha256'):
            if len(spec[key])!=64 or any(c not in '0123456789abcdef' for c in spec[key]):
                raise ValueError('source-file patch content SHA required')
        owner=InterfacePatch(Path(p['root']),spec,Path(p['out'])/('source-file-patch-'+str(index)+'.json'),None)
        owner.audit()
        selected[name]=spec['after_sha256']
    return selected


def load_batch2_recipe(p):
    ref=p['stage_inputs']['batch2']
    if sha(ref['plan'])!=ref['sha256']:
        raise ValueError('frozen B2 source subrecipe plan changed')
    previous=load(ref['plan'])
    if previous.get('kind')!='los-native-batch2-plan' or previous.get('schema')!=1:
        raise ValueError('typed frozen B2 source subrecipe required')
    for key in ('root','out_dir','device_relative','product_file','base_manifest_sha256','source_plan_sha256'):
        if previous[key]!=p[key]:
            raise ValueError('B2 source recipe selection differs: '+key)
    for path,digest in previous['controls'].items():
        if p['controls'].get(path)!=digest or sha(path)!=digest:
            raise ValueError('B2 source recipe control changed: '+path)
    if stage_digest(previous['stage_files'])!=previous['stage_digest']:
        raise ValueError('frozen B2 source recipe stage digest differs')
    if previous['accepted_target_files']!=p['accepted_target_files'] or previous['debugfs']!=p['debugfs']:
        raise ValueError('ICU source/extractor differs from frozen qualified subrecipe')
    # This consumes only immutable source recipes, never failed attempt outputs,
    # a nonexistent B2 PASS receipt or the consumed B2 CID/run directory.
    return previous


def verify_layout_source(p):
    spec=p['abi']['layout_source']
    if p['controls'].get(spec['manifest'])!=spec['sha256'] or sha(spec['manifest'])!=spec['sha256']:
        raise ValueError('public layout source manifest differs')
    root=Path(spec['root'])
    if not root.is_absolute() or ':' in str(root) or root.is_symlink():
        raise ValueError('finite absolute public layout source mount required')
    files=load(spec['manifest'])['files']
    for name in files:
        relative(name)
    if not files or directory_files(root)!=files:
        raise ValueError('public layout source tree differs from exact manifest')
    for path in (p['abi']['layout_plan']['sysroot']['root'],*p['abi']['layout_plan']['reference_include_dirs']):
        if not Path(path).resolve().is_relative_to(root.resolve()):
            raise ValueError('layout source includes escape readonly public mount')
    return {'root':str(root),'manifest_sha256':spec['sha256'],'files':len(files)}


def source_payloads(p):
    """Read-only validation of frozen source-stage inputs, no shared mutations."""
    inputs = p['stage_inputs']
    load_batch2_recipe(p)
    codec = helper(p, 'codec2-source/stage.py', 'batch3_codec_source')
    if codec.tree_sha(Path(inputs['codec2']['archive'])) != load(HERE/'codec2-source/source-pins.json')['source']['tree_sha256']:
        raise ValueError('exact public Codec2 source export required')
    codec.qualify_platform(Path(inputs['codec2']['platform_root']))
    legacy = helper(p, 'legacy-source/stage.py', 'batch3_legacy_source')
    legacy_plan, legacy_files = legacy.payload(Path(inputs['legacy']['source_root']), inputs['legacy'].get('verified_export', False))
    health = helper(p, 'health-source/stage.py', 'batch3_health_source')
    health.verify(inputs['health'].get('platform_root'))
    if inputs.get('libcamera_base'):
        helper(p, 'libcamera-base-source/produce.py', 'batch3_camera_source').verify(inputs['libcamera_base']['binding_root'])
    return codec, legacy_plan, legacy_files, health


def verify(p):
    if p.get('schema') != 1 or p.get('kind') != 'los-native-batch3-plan':
        raise ValueError('batch3 plan schema')
    if sha(__file__) != p['runner_sha256']:
        raise ValueError('runner differs')
    for path, digest in {**p['controls'], **p['tools']}.items():
        if sha(path) != digest:
            raise ValueError('frozen source/control differs: ' + path)
    if len(p['outputs']) != 34 or len({r['target'] for r in p['outputs']}) != 34 or any('NOTICE' in r['target'] for r in p['outputs']):
        raise ValueError('exact34 nonNOTICE outputs required')
    graph = helper(p, 'batch3_graph.py', 'batch3_provider_contract')
    for row in p['outputs']:
        relative(row['target'])
        if graph.build_kind(row) == 'libcamera-base':
            if row['kind'] != 'foss' or row['target'] != 'vendor/lib64/a9-camera/libcamera-base.so':
                raise ValueError('finite FOSS base scope differs')
            continue
        if graph.build_kind(row)=='icu-apex':
            if row['kind']!='los' or row['target'] not in ('vendor/lib64/a9-wrapped-stock/libicui18n.so','vendor/lib64/a9-wrapped-stock/libicuuc.so'):
                raise ValueError('finite ICU scope differs')
            continue
        if graph.build_kind(row) not in ('native', 'storage-apex', 'bpf'):
            raise ValueError('unknown output producer kind')
        for path in row.get('source_candidates') or [row['source']]:
            if not relative(path).startswith(p['out_dir'] + '/'):
                raise ValueError('foreign native provider')
        if not relative(row['metadata_prefix'].rstrip('/')).startswith(p['out_dir'] + '/soong/.intermediates/'):
            raise ValueError('foreign native metadata prefix')
        if graph.build_kind(row)=='storage-apex' and row.get('notice_source_from_metadata') is not True:
            if not relative(row['notice_source']).startswith(p['out_dir']+'/'):
                raise ValueError('foreign storage APEX notice source')
    for key in ('stage_files', 'overlay_files'):
        for path in p[key]:
            relative(path)
    if stage_digest({'device': p['stage_files'], 'overlay': p['overlay_files']}) != p['stage_digest']:
        raise ValueError('combined stage digest differs')
    if {kind:sum(r['kind']==kind for r in p['outputs']) for kind in ('los','project','foss')}!={'los':24,'project':9,'foss':1}:
        raise ValueError('exact24 LOS,9project and one finite FOSS output required')
    if p.get('interface_patch'):
        patch=p['interface_patch']
        if p['controls'].get(patch['path'])!=patch['sha256'] or sha(patch['path'])!=patch['sha256'] or p['overlay_files'].get('hardware/interfaces/current.txt')!=patch['after_sha256']:
            raise ValueError('interface current.txt patch not source-qualified')
    elif 'hardware/interfaces/current.txt' in p['overlay_files'] and not any(spec.get('relative')=='hardware/interfaces/current.txt' for spec in p.get('source_file_patches',[])):
        raise ValueError('current.txt overlay requires exact owned interface patch')
    source_patch_files=source_patch_hashes(p)
    if any(p['overlay_files'].get(path)!=digest for path,digest in source_patch_files.items()):
        raise ValueError('source-file patch after hashes differ from source overlay plan')
    if any(not (path.startswith(CONFIGSTORE + '/') or path=='hardware/interfaces/current.txt' or path in source_patch_files) for path in p['overlay_files']):
        raise ValueError('only configstore external source overlay is owned')
    if not 1 <= p['jobs'] <= 16:
        raise ValueError('bounded native jobs required')
    relative(p['out_dir']); relative(p['device_relative']); relative(p['product_file'])
    for key in ('root', 'out', 'cidfile', 'build_mount', 'container_home'):
        if not Path(p[key]).is_absolute() or '\n' in p[key]:
            raise ValueError('absolute site path required')
    for key in ('out', 'cidfile'):
        if present(Path(p[key])):
            raise ValueError('fresh ' + key + ' required')
    mount = Path(p['build_mount']).resolve()
    if Path(p['cidfile']).resolve().is_relative_to(mount):
        raise ValueError('CID must be local outside build mount')
    if not all(Path(p[key]).resolve().is_relative_to(mount) for key in ('root', 'out')):
        raise ValueError('source/output build mount differs')
    previous = p['predecessor']
    if sha(previous['receipt']) != previous['sha256']:
        raise ValueError('predecessor receipt differs')
    prior = load(previous['receipt'])
    if prior.get('status') != 'PASS' or prior.get('restored_shared_sources') is not True or prior.get('kind') not in ('los-native-batch1','los-native-batch2'):
        raise ValueError('restored predecessor PASS required')
    base = pinned_module(p['batch2_runner'], p['batch2_runner_sha256'], 'batch3_frozen_batch2_helpers')
    old = pinned_module(p['previous_runner'], p['controls'][p['previous_runner']], 'batch3_owned_source_helpers')
    if p['template_sha256'] != old.TEMPLATE_SHA:
        raise ValueError('reviewed lifecycle template pin differs')
    template = old.load_module(p['template'], p['template_sha256'], 'batch3_reviewed_container')
    guard = old.load_module(p['source_preflight'], p['controls'][p['source_preflight']], 'batch3_source_guard')
    if sha(p['manifest']) != p['base_manifest_sha256'] or sha(p['source_plan']) != p['source_plan_sha256']:
        raise ValueError('manifest/source selection differs')
    selection = load(p['source_plan'])
    guard.validate_plan(selection, Path(p['manifest']))
    if selection['root'] != p['root']:
        raise ValueError('selected source root differs')
    source_payloads(p)
    prior_forest(p)
    verify_layout_source(p)
    for row in p['outputs']:
        if row['kind'] in ('los','project') and (not row.get('license_notices') or any(n not in p['controls'] for n in row['license_notices'])):
            raise ValueError('published source notice inputs required')
    # A missing layout proof is not replaced with a guessed version/API. It is a
    # recorded post-build refusal, leaving source-derived artifacts inspectable.
    return base, old, template, guard, selection


def stage_sources(p, snapshot, overlay, verify_expected=True):
    base=pinned_module(p['batch2_runner'],p['batch2_runner_sha256'],'batch3_frozen_source_subrecipe')
    previous=load_batch2_recipe(p)
    base.stage_sources(previous,snapshot)
    codec, legacy_plan, legacy_files, health = source_payloads(p)
    stage_root = snapshot/'rc1m-batch3'
    stage_root.mkdir()
    codec.stage(Path(p['stage_inputs']['codec2']['archive']), Path(p['stage_inputs']['codec2']['platform_root']), stage_root/'codec2-source')
    legacy_root = stage_root/'legacy-source'
    legacy_root.mkdir()
    overlay.mkdir()
    for name, data in legacy_files.items():
        if name.startswith('hardware-interfaces/configstore/'):
            target = overlay/name[len('hardware-interfaces/configstore/'):]
        else:
            target = legacy_root/relative(name)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    health.stage(stage_root/'health-source', p['stage_inputs']['health'].get('platform_root'))
    discovery=helper(p,'soong_discovery.py','batch3_source_discovery').audit(snapshot,overlay)
    save(overlay.parent/'soong-discovery.json',discovery)
    mk = snapshot/p['product_file']
    mk.write_bytes(mk.read_bytes() + p['device_append'].encode())
    observed = {path.relative_to(snapshot).as_posix(): sha(path) for group in ('rc1m-batch2','rc1m-batch3') for path in (snapshot/group).rglob('*') if path.is_file()}
    observed[p['product_file']] = sha(mk)
    external = {CONFIGSTORE + '/' + name: digest for name, digest in directory_files(overlay).items()}
    if p.get('interface_patch'):
        external['hardware/interfaces/current.txt']=p['interface_patch']['after_sha256']
    external.update(source_patch_hashes(p))
    if verify_expected and (observed != p['stage_files'] or external != p['overlay_files']):
        raise ValueError('staged source/recipe differs from combined plan')
    return {p['device_relative'] + '/' + name: digest for name, digest in observed.items()} | external


def install_gate_script(p, stage):
    """Preserve Kati evidence and report collisions before compiling targets.

    Kati may fail after emitting its install file. Audit that evidence as well,
    but a successful audit never clears a failed bootstrap.
    """
    q = shlex.quote
    installs = p['out_dir'] + '/soong/installs-lineage_a9_gsi.mk'
    return '''bootstrap_rc=0
m nothing || bootstrap_rc=$?
install_audit_rc=0
if [[ -f ''' + q(installs) + ''' ]]; then
  cp -- ''' + q(installs) + ' ' + q(str(stage/'installs-after-bootstrap.mk')) + '''
  python3 ''' + q(str(stage/'install_audit.py')) + ''' --plan ''' + q(str(stage/'build-inputs.json')) + ''' --installs ''' + q(str(stage/'installs-after-bootstrap.mk')) + ''' --out ''' + q(str(stage/'install-audit.json')) + ''' --gate || install_audit_rc=$?
else
  echo 'Missing generated install rules; retaining install-audit finding' >&2
  install_audit_rc=1
fi
if (( bootstrap_rc != 0 )); then exit "$bootstrap_rc"; fi
if (( install_audit_rc != 0 )); then echo 'Install audit report has findings; native build remains authoritative'; fi
'''


def build_script(p, stage):
    q = shlex.quote
    return '''#!/usr/bin/env bash
set -euo pipefail
cd ''' + q(p['root']) + '''
unset WITH_ADB_INSECURE A9_RELEASE_KEYS NINJA_ARGS NINJA_EXTRA_ARGS SISO_EXPERIMENTS LD_PRELOAD LD_LIBRARY_PATH
export A9_WITH_GAPPS=false OUT_DIR=''' + q(p['out_dir']) + ''' SOONG_NINJA=ninja
export NINJA_EXTRA_ARGS='-w missingoutfile=err -w oldoutput=err -w outputdir=err'
python3 ''' + q(str(stage/'clock_preflight.py')) + ''' --out ''' + q(str(stage/'clock-canary')) + '''
source build/envsetup.sh
lunch ''' + q(p['lunch']) + '''
certificate="$(get_build_var DEFAULT_SYSTEM_DEV_CERTIFICATE)"
if [[ "$certificate" != 'build/make/target/product/security/testkey' ]]; then
  echo 'Unexpected default app certificate; public testkey required' >&2
  exit 1
fi
''' + install_gate_script(p, stage) + '''python3 ''' + q(str(stage/'batch3_graph.py')) + ''' --plan ''' + q(str(stage/'build-inputs.json')) + ''' --bridge ''' + q(p['out_dir'] + '/soong/Android-lineage_a9_gsi.mk') + ''' --out ''' + q(str(stage/'selection.json')) + ''' --audit-out ''' + q(str(stage/'provider-audit.json')) + ''' --targets ''' + q(str(stage/'m-targets.txt')) + '''
python3 ''' + q(str(stage/'native_closure.py')) + ''' --plan ''' + q(str(stage/'build-inputs.json')) + ''' --targets ''' + q(str(stage/'m-targets.txt')) + ''' --policy ''' + q(str(stage/'native-closure-policy.json')) + ''' --manifest ''' + q(str(stage/'source-manifest.xml')) + ''' --out ''' + q(str(stage/'native-closure.json')) + ''' || echo 'Native dependency analysis is informational; hardware qualification pending'
python3 ''' + q(str(stage/'clock_preflight.py')) + ''' --measure-only --out ''' + q(str(stage/'clock-before-build')) + '''
mapfile -t native_targets < ''' + q(str(stage/'m-targets.txt')) + '''
export NINJA_EXTRA_ARGS="${NINJA_EXTRA_ARGS} -k 0"
m -j''' + str(p['jobs']) + ''' "${native_targets[@]}"
python3 '''+q(str(stage/'batch2_signing.py'))+''' --plan '''+q(str(stage/'build-inputs.json'))+''' --selection '''+q(str(stage/'selection.json'))+''' --tool '''+q(p['out_dir']+'/host/linux-x86/bin/apksigner')+''' --out '''+q(str(stage/'signatures.json'))+'''
''' + (('python3 '+q(str(stage/'aosp_vendor_selection.py'))+' --plan '+q(str(stage/'build-inputs.json'))+' --database '+q(p['out_dir']+'/soong/compliance-metadata/lineage_a9_gsi/compliance-metadata.db')+' --out '+q(str(stage/'aosp-notice'))+'\n') if p.get('qualification_policy')=='hardware' else '') + (('python3 '+q(str(stage/'batch3_native.py'))+' --compile-layout --plan '+q(str(stage/'build-inputs.json'))+' --plan-sha256 '+q(sha(stage/'build-inputs.json'))+' --layout-stage '+q(str(stage))+'\n') if p.get('abi',{}).get('mode')=='final-prepared-inputs' else '')


def compile_layout(p, stage):
    """Called only inside the already owned native container, after m succeeds.

    Produce two compile-only AArch64 objects with identical compiler/sysroot/ABI
    flags and explicit old/new header search roots. Never execute either object.
    """
    stage=Path(stage)
    plan=p['abi']['layout_plan']
    for key,name in [('checker','layout_checker.py'),('contract','layout-contract.json'),('probe','layout-probe.cpp')]:
        if sha(stage/name)!=plan[key]['sha256'] or p['controls'].get(plan[key]['path'])!=plan[key]['sha256']:
            raise ValueError('unqualified native layout '+key)
    checker=pinned_module(stage/'layout_checker.py',plan['checker']['sha256'],'batch3_native_layout_checker')
    contract=load(stage/'layout-contract.json')
    probe=(stage/'layout-probe.cpp').read_bytes()
    if probe!=checker.probe_source(contract):
        raise ValueError('native layout probe differs from source contract')
    compiler=plan['compiler']
    if p['tools'].get(compiler['path'],p['controls'].get(compiler['path']))!=compiler['sha256'] or sha(compiler['path'])!=compiler['sha256']:
        raise ValueError('native layout compiler not qualified')
    sysroot=plan['sysroot']
    if p['controls'].get(sysroot['manifest'])!=sysroot['sha256'] or sha(sysroot['manifest'])!=sysroot['sha256']:
        raise ValueError('native layout sysroot manifest not qualified')
    sysroot_root=Path(sysroot['root']).resolve()
    entries=load(sysroot['manifest'])['files']
    if not entries:
        raise ValueError('empty native layout sysroot manifest')
    for name,digest in entries.items():
        path=sysroot_root/relative(name)
        if not path.resolve().is_relative_to(sysroot_root) or not path.is_file() or sha(path)!=digest:
            raise ValueError('native layout sysroot input differs: '+name)
    flags=plan['common_flags']
    if '--sysroot='+sysroot['root'] not in flags or any(f in ('-o','-c') for f in flags):
        raise ValueError('one common explicit sysroot and compile-only flags required')
    root=Path(p['root'])
    def source_path(value):
        return Path(value) if Path(value).is_absolute() else root/relative(value)
    work=stage/'layout'
    work.mkdir()
    sets={}
    header_digests={}
    for side in ('reference','candidate'):
        headers={}
        includes=[source_path(value) for value in plan[side+'_include_dirs']]
        if not includes:
            raise ValueError('explicit old/new native header include roots required')
        for item in contract['types']:
            name=item['name']
            row=plan[side+'_headers'][name]
            path=source_path(row['path'])
            if path.is_symlink() or not path.is_file():
                raise ValueError('explicit regular native layout header required')
            # Bind the bytes actually selected by the compiler's first matching
            # include root, rather than hash an unrelated similarly named file.
            found=next((base/item['include'] for base in includes if (base/item['include']).is_file()),None)
            if found is None or found.resolve()!=path.resolve():
                raise ValueError('native layout header search selects different input')
            data=path.read_bytes()
            digest=hashlib.sha256(data).hexdigest()
            if side=='reference':
                if digest!=row['sha256'] or p['controls'].get(str(path))!=digest:
                    raise ValueError('official public reference layout header differs')
                provenance={'revision':row['revision']}
            else:
                if not path.resolve().is_relative_to((root/p['out_dir']).resolve()):
                    raise ValueError('candidate layout headers must come from actual native generation')
                provenance={}
            copy=work/'headers'/side/item['include']
            copy.parent.mkdir(parents=True,exist_ok=True)
            copy.write_bytes(data)
            headers[name]={'data':data,'sha256':digest,'provenance':provenance}
            header_digests[side+':'+name]={'path':str(path),'sha256':digest}
        sets[side]=headers
    generation={'kind':'batch3-native-layout-header-generation','status':'PASS',
                'source_plan_sha256':p['source_plan_sha256'],'stage_digest':p['stage_digest'],
                'selection_sha256':sha(stage/'selection.json'),'container_image':p['container_image'],
                'headers':header_digests}
    save(work/'native-header-generation.json',generation)
    generation_sha=sha(work/'native-header-generation.json')
    for row in sets['candidate'].values():
        row['provenance']['native_build_receipt_sha256']=generation_sha
    header_proof=checker.check_headers(contract,sets['reference'],sets['candidate'])
    save(work/'layout-header-proof.json',header_proof)
    receipts={}
    for side in ('reference','candidate'):
        output=work/(side+'.o')
        includes=[str(source_path(value)) for value in plan[side+'_include_dirs']]
        argv=[compiler['path'],*['-I'+value for value in includes],*flags,'-c',str(stage/'layout-probe.cpp'),'-o',str(output)]
        with (work/(side+'-compile.log')).open('w') as log:
            sp.run(argv,check=True,stdout=log,stderr=sp.STDOUT)
        # Ensure no generated header was replaced during compilation.
        for name,item in header_digests.items():
            if sha(item['path'])!=item['sha256']:
                raise ValueError('native layout header changed while compiling')
        receipt={'status':'PASS','probe_source_sha256':hashlib.sha256(probe).hexdigest(),
                 'object_sha256':sha(output),'toolchain_sha256':compiler['sha256'],
                 'sysroot_sha256':sysroot['sha256'],'abi_flags_sha256':stage_digest(flags),
                 'checkedheader_set_sha256':checker.header_set_sha256(header_proof,side),
                 'argv':argv,'native_header_generation_sha256':generation_sha}
        save(work/(side+'-compile.json'),receipt)
        receipts[side]=receipt
    result=checker.compare(contract,header_proof,(work/'reference.o').read_bytes(),(work/'candidate.o').read_bytes(),receipts['reference'],receipts['candidate'])
    save(work/'layout-result.json',result)
    return result


def storage_notice(apex, native_notice):
    """Check the actual embedded notice against its newly built native source."""
    expected = Path(native_notice).read_bytes()
    if not expected or len(expected) > 32*1024**2:
        raise ValueError('bounded nonempty native APEX notice required')
    with zipfile.ZipFile(apex) as archive:
        matches = [r for r in archive.infolist() if r.filename == 'assets/NOTICE.html.gz']
        if len(matches) != 1 or not 0 < matches[0].file_size <= 32*1024**2:
            raise ValueError('unique embedded storage APEX NOTICE required')
        embedded = archive.read(matches[0])
    if embedded != expected:
        raise ValueError('storage APEX embedded notice differs from fresh native notice')
    import io
    with gzip.GzipFile(fileobj=io.BytesIO(embedded)) as stream:
        html = stream.read(64*1024**2 + 1)
    if not html.strip() or len(html) > 64*1024**2 or b'<html' not in html.lower():
        raise ValueError('storage APEX notice is not bounded full HTML')
    return {'status': 'EMBEDDED_NATIVE_NOTICE_PASS', 'member': 'assets/NOTICE.html.gz',
            'sha256': hashlib.sha256(embedded).hexdigest(), 'html_sha256': hashlib.sha256(html).hexdigest(),
            'native_notice_sha256': sha(native_notice), 'bytes': len(embedded)}


def prior_forest(p):
    """Reuse completed snapshots when present; typed B1 supplies retained tinyalsa.

    Failed B2 has no receipt/forest and is never a predecessor input.
    """
    predecessor = load(p['predecessor']['receipt'])
    if 'notice_graph' not in predecessor:
        if predecessor.get('kind')!='los-native-batch1' or predecessor.get('status')!='PASS' or predecessor.get('restored_shared_sources') is not True:
            raise ValueError('only completed typed B1 may lack predecessor notice forest')
        tiny=predecessor['outputs']['vendor/lib64/a9-audio/libtinyalsav2.so']
        choices=[(name,row) for name,row in predecessor['files'].items() if row['path']==tiny['producer_metadata'] and name.endswith('/meta_lic')]
        if len(choices)!=1 or choices[0][1]['sha256']!=tiny['producer_metadata_sha256'] or sha(choices[0][1]['path'])!=choices[0][1]['sha256']:
            raise ValueError('completed B1 retained tinyalsa metadata differs')
        name,row=choices[0]
        return [{'original':name,'path':row['path'],'sha256':row['sha256']}],{}
    ref = predecessor['notice_graph']
    if ref.get('status') != 'PASS' or sha(ref['path']) != ref['sha256']:
        raise ValueError('completed predecessor notice forest required')
    graph = load(ref['path'])
    if graph.get('status') != 'PASS' or graph.get('missing'):
        raise ValueError('incomplete predecessor notice forest')
    root = Path(ref['path']).parent
    roots, texts = [], {}
    for name, row in graph['nodes'].items():
        path = root/relative(row['snapshot'])
        if sha(path) != row['sha256']:
            raise ValueError('predecessor metadata snapshot changed')
        roots.append({'original': name, 'path': str(path), 'sha256': row['sha256']})
    for row in graph['licenses'].values():
        path = root/relative(row['snapshot'])
        if sha(path) != row['sha256']:
            raise ValueError('predecessor license snapshot changed')
        record = {'data': path.read_bytes(), 'provenance': {'kind': 'completed-predecessor-source',
                  'graph_sha256': ref['sha256'], 'source': row['provenance']}}
        if row['path'] in texts and texts[row['path']]['data'] != record['data']:
            raise ValueError('conflicting predecessor license text')
        texts[row['path']] = record
    return roots, texts


def source_license_loader(p, staged_files, base, previous_texts):
    public = base.source_license_loader(p, {})
    def read(name):
        relative(name)
        if name in staged_files:
            path = Path(p['root'])/name
            if path.is_symlink() or sha(path) != staged_files[name]:
                raise ValueError('actual staged notice source changed: ' + name)
            return {'data': path.read_bytes(), 'provenance': {'kind': 'published-stage',
                    'stage_digest': p['stage_digest'], 'path': name}}
        if name in previous_texts:
            return previous_texts[name]
        return public(name)
    return read


def verify_abi(p, outputs, out):
    checker = helper(p, 'legacy-source/abi_check.py', 'batch3_legacy_abi')
    spec = p.get('abi', {})
    if not spec.get('contexts'):
        raise ValueError('whole-consumer linker namespace contexts missing')
    if sha(p['readelf']['path']) != p['readelf']['sha256']:
        raise ValueError('readelf tool changed')
    results, covered = {}, set()
    for namespace, rows in spec['contexts'].items():
        objects = []
        if not rows:
            raise ValueError('empty whole-consumer namespace')
        if not any(r.get('role') == 'consumer' for r in rows):
            raise ValueError('whole-consumer namespace has no consumer')
        for row in rows:
            if row.get('target'):
                target = row['target']
                if target not in outputs:
                    raise ValueError('ABI context names unknown new target')
                source = outputs[target]['source']
                expected = outputs[target]['sha256']
                covered.add(target)
            else:
                source, expected = row['source'], row['sha256']
                if p['controls'].get(source) != expected:
                    raise ValueError('consumer/platform ABI object is not receipt-bound control')
            if sha(source) != expected:
                raise ValueError('ABI context object changed')
            objects.append(checker.inspect(Path(source), Path(p['readelf']['path'])))
        results[namespace] = {'result': checker.verify(objects), 'objects': objects}
    required = {r['target'] for r in p['outputs'] if r.get('required_soname')}
    if not required <= covered:
        raise ValueError('whole-consumer ABI contexts omit new shared-library targets')
    proof = spec.get('layout_proof')
    if not proof or p['controls'].get(proof['path']) != proof['sha256'] or sha(proof['path']) != proof['sha256']:
        raise ValueError('C++ layout proof missing/unqualified; link symbols are insufficient')
    layout = load(proof['path'])
    expected_files = {target: outputs[target]['sha256'] for target in required}
    if layout.get('status') != 'PASS' or layout.get('kind') != 'batch3-cpp-layout-proof' or layout.get('outputs') != expected_files or not layout.get('evidence'):
        raise ValueError('exact new-output C++ layout evidence required; unknown layout refuses')
    # Layout evidence must be independently pinned input, never a boolean supplied
    # by the runner or inferred from successful symbol resolution.
    for item in layout['evidence']:
        if p['controls'].get(item['path']) != item['sha256'] or sha(item['path']) != item['sha256']:
            raise ValueError('layout evidence not qualified by frozen controls')
    result = {'status': 'PASS', 'contexts': results, 'layout_proof': proof,
              'cpp_layout_verified': True, 'runtime_qualified': False}
    save(out/'abi-check.json', result)
    return result


def restore_sources(terminal, overlays, device_swap, restore_common, source_guard):
    if not terminal:
        raise RuntimeError('owned container terminal unproved; retain source/lock owner')
    for overlay in reversed(overlays):
        overlay.restore()
    device_swap.restore()
    restore_common()
    source_guard.restore()


def execute(p, plan_sha, base, old, template, guard, selection):
    root, out = Path(p['root']), Path(p['out'])
    out.mkdir()
    stage = out/'source-stage'
    stage.mkdir()
    save(stage/'build-inputs.json', p)
    source_guard = guard.SourceGuard(selection, p['manifest'], out/'platform-sources.json')
    device = root/p['device_relative']
    snapshot, backup = stage/'device', out/'shared-device-before-build'
    swap = old.DeviceSwap(device, snapshot, backup)
    interface_patch=InterfacePatch(root,p['interface_patch'],out/'interface-current-patch.json',old.no_signals) if p.get('interface_patch') else None
    file_patches=[InterfacePatch(root,spec,out/('source-file-patch-'+str(index)+'.json'),old.no_signals) for index,spec in enumerate(p.get('source_file_patches',[]))]
    overlay_source = stage/'configstore-overlay'
    overlay = DirectoryOverlay(root/CONFIGSTORE, overlay_source, out/'shared-configstore-before-build',
                               out/'configstore-overlay.json', old.no_signals)
    terminal, patched = True, False
    common, before, selected = root/'vendor/lineage/config/common.mk', None, None
    owner, receipt = p['owner'], None
    def restore_common():
        if patched:
            if common.read_bytes() != selected:
                raise RuntimeError('selected Lineage source changed; retain owner')
            common.write_bytes(before)
    for sig in SIGNALS:
        signal.signal(sig, template.stop_signal)
    with (root/'.build-lock').open('r+') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if lock.read().strip() != 'free':
            raise RuntimeError('existing lock owned; never break')
        lock.seek(0); lock.truncate(); lock.write(owner+'\n'); lock.flush()
        try:
            clock=Path(selection['toolkit_source'])/'scripts/los24/release/clock_preflight.py'
            with (out/'clock-before-source-swaps.log').open('w') as log:
                sp.run([sys.executable,str(clock),'--root',str(root),'--measure-only','--out',str(out/'clock-before-source-swaps')],check=True,stdout=log,stderr=sp.STDOUT)
            source_guard.select()
            if shutil.disk_usage(p['toolkit']).free < 15*1024**3:
                raise RuntimeError('retain15GiB local free')
            archive = stage/'device.tar'
            with archive.open('wb') as stream:
                sp.run(['git', '-C', selection['device_source'], 'archive', selection['device_commit']], stdout=stream, check=True)
            snapshot.mkdir()
            with tarfile.open(archive) as source:
                source.extractall(snapshot, filter='data')
            staged_files = stage_sources(p, snapshot, overlay_source)
            release_patch = Path(selection['toolkit_source'])/'scripts/los24/release/lineage-common.patch'
            before = common.read_bytes()
            sp.run(['git', '-C', str(root/'vendor/lineage'), 'apply', '--check', str(release_patch)], check=True)
            with old.no_signals():
                sp.run(['git', '-C', str(root/'vendor/lineage'), 'apply', str(release_patch)], check=True)
                patched, selected = True, common.read_bytes()
            swap.install()
            overlay.install()
            if interface_patch:
                interface_patch.apply()
            for source_patch in file_patches:
                source_patch.apply()
            guard.api_contract(root, p['manifest'], Path(selection['device_source']), device_tree=device)
            shutil.copyfile(Path(selection['toolkit_source'])/'scripts/los24/release/clock_preflight.py', stage/'clock_preflight.py')
            shutil.copyfile(HERE/'batch3_graph.py', stage/'batch3_graph.py')
            shutil.copyfile(HERE/'install_audit.py', stage/'install_audit.py')
            shutil.copyfile(HERE/'native_closure.py', stage/'native_closure.py')
            shutil.copyfile(HERE/'native-closure-policy.json', stage/'native-closure-policy.json')
            shutil.copyfile(p['manifest'], stage/'source-manifest.xml')
            shutil.copyfile(HERE/'batch2_signing.py',stage/'batch2_signing.py')
            shutil.copyfile(HERE/'aosp_vendor_selection.py',stage/'aosp_vendor_selection.py')
            if p.get('abi',{}).get('mode')=='final-prepared-inputs':
                layout_plan=p['abi']['layout_plan']
                for key,name in [('checker','layout_checker.py'),('contract','layout-contract.json'),('probe','layout-probe.cpp')]:
                    if sha(layout_plan[key]['path'])!=layout_plan[key]['sha256']:
                        raise ValueError('layout input changed:'+key)
                    shutil.copyfile(layout_plan[key]['path'],stage/name)
                shutil.copyfile(__file__,stage/'batch3_native.py')
            script = stage/'build-extra.sh'
            script.write_text(build_script(p, stage))
            image = sp.check_output(['sudo', 'podman', 'image', 'inspect', '--format', '{{.Id}}', p['container_tag']], text=True).strip().removeprefix('sha256:')
            if image != p['container_image']:
                raise ValueError('pinned local image differs')
            cid = Path(p['cidfile'])
            cid.parent.mkdir(parents=True, exist_ok=False)
            label = os.urandom(16).hex()
            name = owner+'-'+label
            if sp.run(['sudo', 'podman', 'container', 'exists', name]).returncode != 1:
                raise RuntimeError('owned container name not fresh')
            argv = ['sudo', 'podman', 'run', '--rm', '--pull=never', '--network=none', '--name', name,
                    '--label', 'a9.owner='+label, '--cidfile', str(cid), '--user', str(os.getuid())+':'+str(os.getgid()),
                    '--memory', p['memory'], '--memory-swap', '-1', '--cpu-shares', '128', '--blkio-weight', '10',
                    '-v', p['build_mount']+':'+p['build_mount'], '-e', 'HOME='+p['container_home'],
                    '-w', str(root), '-v',p['abi']['layout_source']['root']+':'+p['abi']['layout_source']['root']+':ro',image, 'bash', str(script)]
            save(out/'container-argv.json', argv)
            try:
                template.native_container(argv, out/'native-build.log', cid, name, label)
            except template.CleanupUncertain:
                terminal = False
                raise
            selected_graph = load(stage/'selection.json')
            graph_helper = helper(p, 'batch3_graph.py', 'batch3_provider_result')
            fresh = graph_helper.select(p, root/(p['out_dir']+'/soong/Android-lineage_a9_gsi.mk'))
            if selected_graph != fresh:
                raise ValueError('fresh graph selection changed after build')
            files = {}
            for row in selected_graph['records'].values():
                for key in ('source', 'metadata'):
                    path = row[key]
                    if path is None:
                        continue
                    files[path] = old.copy_output(root/path, out/'native-outputs'/path)
            signing=load(stage/'signatures.json')
            signing_tool=root/(p['out_dir']+'/host/linux-x86/bin/apksigner')
            if sha(signing_tool)!=signing['tool_sha256']:
                raise ValueError('fresh native signer differs')
            signer_copy=old.copy_output(signing_tool,out/'host-tools/apksigner')
            signer_jar=root/(p['out_dir']+'/host/linux-x86/framework/apksigner.jar')
            signer_jar_copy=old.copy_output(signer_jar,out/'host-tools/apksigner.jar')
            certpath=root/'build/make/target/product/security/testkey.x509.pem'
            cert_copy=old.copy_output(certpath,out/'host-tools/testkey.x509.pem')
            if p['controls'].get(str(certpath))!=cert_copy['sha256']:
                raise ValueError('public test certificate control differs')
            signing['source_trace']={'tool_source':str(signing_tool),'tool_copy':signer_copy,'implementation_source':str(signer_jar),'implementation_copy':signer_jar_copy,'certificate_source':str(certpath),'certificate_copy':cert_copy,'certificate_source_sha256':p['controls'][str(certpath)],'source_plan_sha256':p['source_plan_sha256'],'base_manifest_sha256':p['base_manifest_sha256'],'stage_digest':p['stage_digest']}
            p2=load_batch2_recipe(p)
            icu,traces=base.extract_icu(p2,out,old)
            outputs, artifact_checks, notice_exports = {}, {}, {}
            inspector = helper(p, 'platform-extra/inspect_elf.py', 'batch3_elf_inspector')
            for row in p['outputs']:
                if graph_helper.build_kind(row) == 'libcamera-base':
                    continue
                if graph_helper.build_kind(row)=='icu-apex':
                    icupayload,icumeta=icu[row['target']]
                    copied=old.copy_output(icupayload,out/'payloads'/row['target'])
                    record={'source':None,'metadata':None}
                    metadata={'path':str(icumeta),'sha256':sha(icumeta)}
                    payload=icupayload
                else:
                    record = selected_graph['records'][row['module']]
                    payload=Path(files[record['source']]['path'])
                # ICU has separately source-qualified extraction metadata.
                if graph_helper.build_kind(row)=='icu-apex':
                    pass
                elif record['metadata'] is None:
                    custom = out/'native-outputs'/('bpf-'+row['module']+'.json')
                    save(custom, {'kind': 'native-bpf-producer', 'module': row['module'],
                                  'source': record['source'], 'sha256': sha(payload),
                                  'selection_bridge_sha256': selected_graph['bridge_sha256'],
                                  'source_plan_sha256': p['source_plan_sha256'],
                                  'stage_digest': p['stage_digest'], 'machine': 247,
                                  'source_controls': p['controls']})
                    metadata = {'path': str(custom), 'sha256': sha(custom)}
                else:
                    metadata = files[record['metadata']]
                copied = old.copy_output(payload, out/'payloads'/row['target'])
                if row['target'].endswith(('.apk','.jar')):
                    artifact=helper(p,'batch2_artifacts.py','batch3_resource_artifact')
                    check=artifact.verify(Path(copied['path']),row['target'],p['public_certificate_sha256'])
                    if row['target'].endswith('.apk'):
                        proof=signing['outputs'][row['target']]
                        if proof['status']!='PASS' or proof['source']!=record['source'] or proof['sha256']!=copied['sha256'] or proof['certificate_sha256']!=p['public_certificate_sha256']:
                            raise ValueError('retained APK differs from actual cryptographic verification')
                elif graph_helper.build_kind(row) == 'storage-apex':
                    notice_source=graph_helper.notice_source(row,record)
                    notice_path=root/notice_source
                    native_notice=old.copy_output(notice_path,out/'native-outputs'/notice_source)
                    files[notice_source]=native_notice
                    check = storage_notice(Path(copied['path']), Path(native_notice['path']))
                elif graph_helper.build_kind(row) == 'bpf':
                    data = Path(copied['path']).read_bytes()
                    if len(data)<64 or data[:6]!=b'\x7fELF\x02\x01' or int.from_bytes(data[16:18],'little')!=1 or int.from_bytes(data[18:20],'little')!=247:
                        raise ValueError('BPF ELF64 little-endian EM_BPF relocatable required')
                    check = {'type':1, 'machine':247, 'class':64}
                else:
                    data=Path(copied['path']).read_bytes()
                    if row.get('required_soname'):
                        check=inspector.inspect(data,row['required_soname'])
                    else:
                        if len(data)<64 or data[:6]!=b'\x7fELF\x02\x01' or int.from_bytes(data[16:18],'little') not in (2,3) or int.from_bytes(data[18:20],'little')!=183:
                            raise ValueError('native service must be AArch64 ELF64 executable')
                        check={'elf_class':64,'machine':183,'elf_type':int.from_bytes(data[16:18],'little')}
                check = {**check,'status':'PASS','payload_sha256':copied['sha256']}
                artifact_checks[row['target']] = check
                notices=[]
                for source in row['license_notices']:
                    if sha(source)!=p['controls'][source]:
                        raise ValueError('published source notice changed')
                    if source not in notice_exports:
                        notice_exports[source]=old.copy_output(source,out/'license-inputs'/(str(len(notice_exports))+'-'+Path(source).name))
                    notices.append(notice_exports[source])
                outputs[row['target']] = dict(source=copied['path'], sha256=copied['sha256'], bytes=copied['bytes'],
                        kind=row['kind'], module=row['module'], native_source=record['source'], native_metadata=record['metadata'],
                        producer_metadata=metadata['path'], producer_metadata_sha256=metadata['sha256'],
                        license_trace={'status': 'SOURCE_LICENSES_ONLY_FINAL_NOTICE_PENDING','notices':notices})
            camera_result = None
            if p['stage_inputs'].get('libcamera_base'):
                camera = p['stage_inputs']['libcamera_base']
                module = helper(p, 'libcamera-base-source/produce.py', 'batch3_camera_producer')
                target = module.verify(camera['binding_root'])['target']
                destination = out/'foss-extension'/target
                camera_result = module.produce(camera['binding_root'], camera['artifact'], destination)
                camera_result['source'] = str(destination)
                camera_plan = module.verify(camera['binding_root'])
                camera_result.update(kind='qualified-libcamera-base-component',accepted_component_plan_sha256=sha(HERE/'libcamera-base-source/producer-plan.json'),
                                     accepted_sibling_sha256=camera_plan['accepted_sibling']['sha256'],
                                     source_revision=camera_plan['source']['revision'],
                                     native_evidence=camera_plan['producer_evidence'],
                                     source_archives=camera_plan['source_archives'],
                                     notice_files=camera_plan['notice_files'])
                camera_metadata=out/'foss-extension/producer-metadata.json'
                save(camera_metadata,camera_result)
                base_row=next(r for r in p['outputs'] if graph_helper.build_kind(r)=='libcamera-base')
                outputs[target]=dict(source=str(destination),sha256=sha(destination),bytes=destination.stat().st_size,kind='foss',
                                     module=base_row.get('module','libcamera-base'),native_source=camera_plan['native_build_target'],native_metadata=None,
                                     producer_metadata=str(camera_metadata),producer_metadata_sha256=sha(camera_metadata),
                                     source_component='libcamera',license_trace={'status':'SOURCE_LICENSES_ONLY_FINAL_NOTICE_PENDING','notice_files':camera_plan['notice_files']})
                artifact_checks[target]={'status':'PASS','payload_sha256':sha(destination),**inspector.inspect(destination.read_bytes(),'libcamera-base.so')}
            if len(outputs)!=34:
                raise ValueError('exact34 retained outputs required')
            if p.get('qualification_policy')=='hardware':
                original=stage/'aosp-notice/NOTICE.xml.gz'
                captured=old.copy_output(original,out/'aosp-vendor-NOTICE.xml.gz')
                aosp_trace={'path':'aosp-vendor-NOTICE.xml.gz','sha256':captured['sha256'],
                    'module':'notice_xml_vendor','tool':'gen_notice_xml',
                    'tool_sha256':sha(root/(p['out_dir']+'/host/linux-x86/bin/gen_notice_xml')),
                    'metadata_db_sha256':sha(root/(p['out_dir']+'/soong/compliance-metadata/lineage_a9_gsi/compliance-metadata.db')),
                    'diagnostics':'aosp-notice/report.json; AOSP license warnings are informational'
                    }
                shutil.copytree(stage/'aosp-notice',out/'aosp-notice')
                aosp_trace.update({'report_sha256':sha(out/'aosp-notice/report.json')})
                graph={'status':'AOSP_VENDOR_NOTICE','nodes':{},'missing':[]}
                abi={'status':'REPORT_ONLY','runtime_qualified':False,'binding_check':'coordinator hardware vendor-service linker logs'}
                qualifications={'consumer_abi':'hardware-qualification'};qualified=True
            else:
                aosp_trace=None
                roots, texts = prior_forest(p)
                roots += p.get('notice_roots',[])
                roots += [{'original': row['metadata'], 'path': files[row['metadata']]['path'], 'sha256': files[row['metadata']]['sha256']}
                          for row in selected_graph['records'].values() if row['metadata']]
                notice_graph = helper(p, 'notice_graph.py', 'batch3_notice_capture')
                graph = notice_graph.snapshot(root, out/'notice-graph', roots, source_license_loader(p, staged_files, base, texts))
                qualifications={}
                if p.get('abi',{}).get('mode')=='final-prepared-inputs':
                    abi={'status':'PENDING_FINAL_PREPARED_INPUTS','cpp_layout_verified':False,'runtime_qualified':False}
                    qualifications['consumer_abi']='pending-final-prepared-inputs'
                    qualified=graph['status']=='PASS'
                    layout=load(stage/'layout/layout-result.json')
                    if layout.get('status')!='SOURCE_COMPILED_LAYOUT_AND_ENUM_DATA_PASS':
                        raise ValueError('actual native layout probe result not complete')
                    abi['native_layout_probe']=layout
                    abi['layout_artifacts']={str(x.relative_to(stage)):old.copy_output(x,out/'layout-proof'/x.relative_to(stage/'layout')) for x in (stage/'layout').rglob('*') if x.is_file()}
                    save(out/'abi-check.json',abi)
                else:
                    try:
                        abi = verify_abi(p, outputs, out)
                    except (ValueError, FileNotFoundError, sp.CalledProcessError) as error:
                        abi = {'status': 'REFUSED', 'reason': str(error), 'cpp_layout_verified': False}
                        save(out/'abi-check.json', abi)
                    qualified = graph['status'] == 'PASS' and abi['status'] == 'PASS'
            receipt = dict(schema=1, status='BUILT_PENDING_RESTORATION', kind='los-native-batch3',
                    restored_shared_sources=False, materialized=False, plan_sha256=plan_sha,
                    base_manifest_sha256=p['base_manifest_sha256'], source_plan_sha256=p['source_plan_sha256'],
                    stage_digest=p['stage_digest'], runner_sha256=sha(__file__), template_sha256=p['template_sha256'],
                    batch2_runner_sha256=p['batch2_runner_sha256'], container_image=image,
                    controls=p['controls'], tools=p['tools'], selection=selected_graph, files=files, outputs=outputs,
                    artifact_checks=artifact_checks, abi=abi, qualifications=qualifications, libcamera_base=camera_result,
                    signing=signing,icu_extraction=traces,
                    notice={'status':'PENDING_AOSP_APPENDIX' if aosp_trace is not None else 'REFUSED',
                            'reason':'AOSP native NOTICE captured; source appendix assembled with final inputs' if aosp_trace is not None else 'final per-destination producer/license closure pending'},
                    aosp_vendor_notice=aosp_trace,
                    notice_graph={'status': graph['status'], 'path': str(out/'notice-graph/graph.json'),
                                  'sha256': sha(out/'notice-graph/graph.json') if aosp_trace is None else None, 'nodes': len(graph['nodes']), 'missing': graph['missing']})
            save(out/'native-build.json', receipt)
        finally:
            for sig in SIGNALS:
                signal.signal(sig, signal.SIG_IGN)
            restore_sources(terminal, [overlay]+([interface_patch] if interface_patch else [])+file_patches, swap, restore_common, source_guard)
            lock.seek(0)
            if lock.read().strip() != owner:
                raise RuntimeError('owner changed; retain marker')
            lock.seek(0); lock.truncate(); lock.write('free\n'); lock.flush()
    receipt['status'] = 'PASS' if qualified else 'REFUSED_QUALIFICATION'
    receipt['restored_shared_sources'] = True
    save(out/'native-build.json', receipt)
    save(out/'binding.json', {'schema': 1, 'kind': 'los-native-batch3-binding',
         'receipt_sha256': sha(out/'native-build.json'), 'plan_sha256': plan_sha, 'files': outputs, 'notice': receipt['notice']})
    if not qualified:
        raise ValueError('native build retained, sources restored; exact ABI/layout or static NOTICE closure remains refused')
    print('Batch3 native PASS34; sources restored; final NOTICE remains a separate qualified materializer action.')
    return receipt


def prepare_profile(p, profile, profile_sha):
    if sha(profile) != profile_sha:
        raise ValueError('separate final profile SHA differs')
    receipt = load(Path(p['out'])/'native-build.json')
    if receipt.get('status') != 'PASS' or receipt.get('restored_shared_sources') is not True:
        raise ValueError('native PASS and restored sources required before final preparation')
    path = HERE/'real_materialize.py'
    if p['controls'].get(str(path)) != sha(path):
        raise ValueError('root materializer is not frozen control')
    # Root owns all binding, final source copies and NOTICE rendering. Never build
    # an image here; profile hash is a separate CLI input to avoid a plan cycle.
    sp.run([sys.executable, str(path), '--profile', str(profile), '--prepare-inputs',
            '--out', str(Path(p['out'])/'final-inputs')], check=True)
    if sha(profile) != profile_sha:
        raise ValueError('final profile changed during preparation')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--plan', required=True, type=Path)
    p.add_argument('--plan-sha256', required=True)
    p.add_argument('--execute', action='store_true')
    p.add_argument('--check', action='store_true')
    p.add_argument('--profile', type=Path)
    p.add_argument('--profile-sha256')
    p.add_argument('--compile-layout',action='store_true',help=argparse.SUPPRESS)
    p.add_argument('--layout-stage',type=Path,help=argparse.SUPPRESS)
    args = p.parse_args()
    if args.execute and args.check:
        p.error('choose check or execute')
    if (args.profile is None) != (args.profile_sha256 is None):
        p.error('profile and separate profile hash required together')
    if args.profile is not None and not args.execute:
        p.error('final preparation follows explicit execution only')
    if sha(args.plan) != args.plan_sha256:
        p.error('plan hash differs')
    plan = load(args.plan)
    if args.compile_layout:
        if args.execute or args.check or args.profile or not args.layout_stage:
            p.error('internal compile-only layout invocation requires only pinned plan and layout-stage')
        if sha(__file__)!=plan['runner_sha256']:
            p.error('internal runner copy differs')
        compile_layout(plan,args.layout_stage)
        return
    if args.layout_stage:
        p.error('layout-stage is internal compile-only input')
    helpers = verify(plan)
    if not args.execute:
        print('Batch3 read-only source/control check PASS34; no lock/container/output')
        return
    execute(plan, args.plan_sha256, *helpers)
    if args.profile is not None:
        prepare_profile(plan, args.profile, args.profile_sha256)


if __name__ == '__main__':
    main()
