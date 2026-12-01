#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Read-only audit of the selected Ninja command closure before compilation.

Refuse Lineage kernel generation, undeclared sandbox tools and unreviewed raw
host scripts. Source hashes qualify the reviewed scripts and generic bionic
UAPI. This checks build inputs, not arbitrary command behavior or native ABI.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shlex
import subprocess
import xml.etree.ElementTree as ET

STR = r'"(?:\\.|[^"\\])*"'
SCRIPT = re.compile(r'\.(?:py|sh|pl)$')
BLOCKED = ('generated_kernel_includes', 'generated_kernel_headers',
           'prebuilt_kernel_includes', 'vendor/lineage/tools/clean_headers.sh',
           'headers_install')


def sha(data):
    return hashlib.sha256(data).hexdigest()


def relative(name):
    p = Path(name)
    if not name or p.is_absolute() or '..' in p.parts or '$' in name:
        raise ValueError('literal contained closure path required: ' + name)
    return name


def scripts(command):
    """Executed script positions, excluding packaging lists and generated .py data."""
    if not re.search(r'\.(?:py|sh|pl)\b', command):return []
    result, parts, words = [], [], []
    lexer = shlex.shlex(command, posix=True, punctuation_chars=';&|()')
    lexer.whitespace_split = True
    lexer.commenters = ''
    for token in lexer:
        if token and all(c in ';&|()' for c in token):
            if words:parts.append(words)
            words = []
        else:words.append(token)
    if words:parts.append(words)
    for words in parts:
        while words and (words[0] in ('(', ')', 'do', 'then', 'else', '!') or re.match(r'^[A-Za-z_]\w*=', words[0])):
            words.pop(0)
        if not words:continue
        if SCRIPT.search(words[0]):result.append(words[0])
        elif Path(words[0]).name in ('sh', 'bash', 'python', 'python3', 'perl'):
            args = words[1:]
            if Path(words[0]).name in ('sh', 'bash') and '-c' in args:
                index = args.index('-c')
                if index + 1 < len(args):result.extend(scripts(args[index + 1]))
                continue
            while args and args[0].startswith('-'):
                if args[0] in ('-c', '-m'):args = [];break
                args.pop(0)
            if args and SCRIPT.search(args[0]):result.append(args[0])
    return result


def manifest(data):
    text = data.decode()
    commands = [json.loads(x) for x in re.findall(r'\bcommand:\s*(' + STR + ')', text)]
    copies = {}
    for block in re.findall(r'copy_before:\s*\{([^{}]*)\}', text, re.S):
        fields = {k:json.loads(v) for k,v in re.findall(r'\b(from|to):\s*(' + STR + ')', block)}
        if set(fields) != {'from', 'to'}:raise ValueError('complete sandbox copy required')
        if fields['to'] in copies and copies[fields['to']] != fields['from']:
            raise ValueError('conflicting sandbox copy target')
        copies[fields['to']] = fields['from']
    if not commands:raise ValueError('empty sandbox command manifest')
    return commands, copies


def manifest_sources(commands, out_dir):
    """Resolve manifests before compilation from Soong's raw write-file inputs.

    A cached destination can be absent or stale until Ninja runs its copy rule.
    The fresh graph names the content-addressed source, already written by Soong.
    """
    wanted = {relative(x.strip('"\'')) for x in re.findall(r'--manifest\s+([^\s]+\.sbox\.textproto)', commands)}
    result = {}
    for raw, target in re.findall(r'\bcmp\s+-s\s+(\S+)\s+(\S+\.sbox\.textproto)(?:\s|;)', commands):
        raw, target = relative(raw), relative(target)
        if target not in wanted:continue
        if (not raw.startswith(out_dir.rstrip('/') + '/soong/raw-') or
                not re.fullmatch(r'[0-9a-f]{40}', Path(raw).name)):
            raise ValueError('content-addressed Soong manifest source required')
        if target in result and result[target] != raw:raise ValueError('ambiguous manifest write-file producer')
        result[target] = raw
    if set(result) != wanted:raise ValueError('fresh manifest producer required; do not read cached destinations')
    return result


def audit(commands, policy, reader):
    errors, sandboxes, checked_scripts, gpt = [], [], {}, []
    def source(spec):
        name = relative(spec['path'])
        if sha(reader(name)) != spec['sha256']:raise ValueError('pinned source differs: ' + name)
        return name
    for item in policy['uapi_headers']:source(item)
    def script(name, where):
        name = relative(name)
        spec = policy['scripts'].get(name)
        if spec is None:
            errors.append({'where':where, 'reason':'unreviewed executed host script', 'script':name})
        else:
            source(dict(spec, path=name))
            checked_scripts[name] = spec['sha256']
    paths = set()
    lines = commands.splitlines()
    for number, line in enumerate(lines, 1):
        for token in BLOCKED:
            if token in line:errors.append({'line':number, 'reason':'Lineage kernel generation in closure', 'token':token})
        paths.update(re.findall(r'--manifest\s+([^\s]+\.sbox\.textproto)', line))
        if 'libgptutils.qti/' in line and ' -c ' in line:
            valid = ('-D_BSG_FRAMEWORK_KERNEL_HEADERS' in line and
                     '-D_GENERIC_KERNEL_HEADERS' not in line and
                     'bionic/libc/kernel/uapi' in line)
            gpt.append({'line':number, 'generic_bionic_uapi_with_bsg':valid})
            if not valid:errors.append({'line':number, 'reason':'BootControl BSG or generic UAPI flags changed'})
        if 'sbox --sandbox' not in line:
            for name in scripts(line):script(name, 'command:' + str(number))
    for path in sorted(paths):
        path = relative(path.strip('"\''))
        data = reader(path)
        body, copies = manifest(data)
        record = {'path':path, 'sha256':sha(data), 'commands':len(body), 'copied_inputs':len(copies), 'scripts':[]}
        for command in body:
            for token in BLOCKED:
                if token in command:errors.append({'manifest':path, 'reason':'Lineage kernel generation in sandbox', 'token':token})
            for target in set(re.findall(r'__SBOX_SANDBOX_DIR__/(tools/[\w./+@=-]+)', command)):
                if target not in copies:
                    errors.append({'manifest':path, 'reason':'undeclared sandbox tool', 'tool':target})
            for name in scripts(command):
                target = name.removeprefix('__SBOX_SANDBOX_DIR__/')
                if target not in copies:
                    errors.append({'manifest':path, 'reason':'undeclared sandbox script', 'script':name})
                    continue
                script(copies[target], path)
                if copies[target] in ('external/minijail/gen_constants.sh', 'external/minijail/gen_syscalls.sh'):
                    invocation = re.search(re.escape(name) + r'\s+(\S+)\s+(\S+)\s*$', command)
                    if (not invocation or not invocation[1].startswith('__SBOX_SANDBOX_DIR__/out/soong/.intermediates/external/minijail/')
                            or not invocation[1].endswith('.o') or not invocation[2].startswith('__SBOX_SANDBOX_DIR__/out/')):
                        errors.append({'manifest':path, 'reason':'unreviewed minijail script mode; preprocessed two-argument input required'})
                record['scripts'].append(copies[target])
        sandboxes.append(record)
    if policy.get('require_bootctrl', True) and len(gpt) != 2:
        errors.append({'reason':'exact two BootControl source compilation commands required', 'found':len(gpt)})
    if not lines or not paths:errors.append({'reason':'empty native command or sandbox closure'})
    return {'status':'FAIL' if errors else 'PASS', 'commands_sha256':sha(commands.encode()),
            'command_count':len(lines), 'sandbox_count':len(paths), 'sandboxes':sandboxes,
            'reviewed_scripts':checked_scripts, 'gpt_compiles':gpt, 'errors':errors,
            'scope':'Input and host-script closure only; no commands executed, native ABI or hardware qualification.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--plan', required=True, type=Path)
    parser.add_argument('--targets', required=True, type=Path)
    parser.add_argument('--policy', required=True, type=Path)
    parser.add_argument('--manifest', required=True, type=Path, help='qualified manifest copy inside the container mount')
    parser.add_argument('--out', required=True, type=Path)
    args = parser.parse_args()
    plan = json.loads(args.plan.read_text());root = Path(plan['root'])
    policy = json.loads(args.policy.read_text())
    # The container gets an exact copy of the public, control-pinned policy.
    ref = plan['closure_policy']
    if plan['controls'].get(ref['path']) != ref['sha256'] or ref['sha256'] != sha(args.policy.read_bytes()):
        raise ValueError('closure policy absent from pinned controls')
    if sha(args.manifest.read_bytes()) != plan['base_manifest_sha256']:
        raise ValueError('closure manifest copy differs from pinned base')
    projects = {x.get('path', x.get('name')):x.get('revision') for x in ET.parse(args.manifest).getroot().findall('project')}
    for spec in [*policy['uapi_headers'], *policy['scripts'].values()]:
        if projects.get(spec['project']) != spec['revision']:raise ValueError('closure source project/revision differs')
    tool = root/'prebuilts/build-tools/linux-x86/bin/ninja'
    if plan['tools'].get(str(tool)) != sha(tool.read_bytes()):raise ValueError('closure Ninja not qualified')
    targets = args.targets.read_text().splitlines()
    if not targets:raise ValueError('empty closure target list')
    commands_file = args.out.with_suffix('.commands.txt')
    with commands_file.open('w') as output:
        subprocess.run([str(tool), '-f', plan['out_dir']+'/combined-lineage_a9_gsi.ninja', '-t', 'commands', *targets],
                       cwd=root, stdout=output, check=True)
    commands = commands_file.read_text()
    raw_manifests = manifest_sources(commands, plan['out_dir'])
    def read(name):
        data = (root/relative(raw_manifests.get(name, name))).read_bytes()
        if name in raw_manifests and hashlib.sha1(data).hexdigest() != Path(raw_manifests[name]).name:
            raise ValueError('Soong raw manifest content digest differs')
        return data
    result = audit(commands, policy, read)
    result['manifest_sources'] = raw_manifests
    result.update(targets=targets, policy_sha256=sha(args.policy.read_bytes()), ninja_sha256=sha(tool.read_bytes()))
    args.out.write_text(json.dumps(result, indent=2)+'\n')
    print('Native command closure ' + result['status'] + ': ' + str(result['sandbox_count']) + ' sandbox manifests')
    if result['status'] != 'PASS':raise SystemExit(1)


if __name__ == '__main__':main()
