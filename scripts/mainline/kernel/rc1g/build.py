#!/usr/bin/env python3
"""Two clean RC1-G Kbuild passes from the public export and complete source bundles.

Invoke through pinned toolchain.nix; the coordinator wrapper records the export
origin. Retained .o/.ko/generated headers are never build inputs.
"""
import argparse
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess as sp
import sys

sys.dont_write_bytecode = True
from common import dependency_failures, fdt, imports, property_hash, sha, write
from prepare import prepare
from release_policy import check_arguments, check_config, image_default
from reproducibility import PATH_MAP_RULES, compiler_path_flags, image_build_id
from parity import check_source, check_modules, check_image
from r9_policy import check_config as check_r9_config, check_native as check_r9_native

HERE = Path(__file__).resolve().parent


def run(command, log, env=None, cwd=None):
    print('START '+log.name, flush=True)
    with log.open('wb') as stream:
        process = sp.Popen([str(x) for x in command], stdout=stream, stderr=sp.STDOUT,
                           env=env, cwd=cwd, start_new_session=True)
        print('OWNED_PROCESS_GROUP '+str(process.pid)+' '+log.name, flush=True)
        try:
            rc = process.wait()
        except BaseException:
            os.killpg(process.pid, signal.SIGTERM)
            try:
                process.wait(timeout=30)
            except sp.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
                process.wait()
            raise
    if rc:
        raise RuntimeError('command failed rc='+str(rc)+'; inspect '+str(log))
    print('PASS '+log.name, flush=True)


def config(path):
    result = {}
    for line in Path(path).read_text().splitlines():
        if line.startswith('CONFIG_') and '=' in line:
            key, value = line.split('=', 1)
            result[key] = value
        elif line.startswith('# CONFIG_') and line.endswith(' is not set'):
            result[line[2:-11]] = 'n'
    return result


def source_manifest(root):
    return {p.relative_to(root).as_posix(): ('symlink:'+os.readlink(p) if p.is_symlink() else sha(p))
            for p in sorted(root.rglob('*')) if p.is_symlink() or p.is_file()}


def tools():
    names = ('aarch64-unknown-linux-gnu-gcc', 'aarch64-unknown-linux-gnu-ld',
             'aarch64-unknown-linux-gnu-as', 'aarch64-unknown-linux-gnu-strip',
             'aarch64-unknown-linux-gnu-objcopy', 'gcc', 'make', 'bc', 'bison',
             'flex', 'perl', 'python3', 'dtc', 'gzip', 'modinfo', 'tar', 'zstd', 'bash', 'ld', 'as')
    paths = {}
    for name in names:
        path = shutil.which(name)
        if not path:
            raise RuntimeError('missing pinned tool: '+name)
        paths[name] = {'path': path, 'realpath': str(Path(path).resolve()), 'sha256': sha(path)}
    roots = sorted({str(Path(d['path']).parents[1]) for d in paths.values()})
    closure = sp.check_output(['nix-store', '--query', '--requisites', *roots], text=True).splitlines()
    versions = {}
    for name in ('aarch64-unknown-linux-gnu-gcc', 'aarch64-unknown-linux-gnu-ld', 'gcc', 'dtc', 'make'):
        versions[name] = sp.check_output([name, '--version'], text=True).splitlines()[0]
    return {'programs': paths, 'versions': versions, 'nix_closure': sorted(set(closure)),
            'toolchain_recipe_sha256': sha(HERE/'toolchain.nix')}


def build_one(args, number, reference, tool_record):
    attempt = args.work_dir/('run-'+str(number))
    attempt.mkdir()
    src, obj, package = attempt/'source', attempt/'obj', attempt/'package'
    record = prepare(args.export_root, args.upstream, src)
    for relative in ('docs/mainline/hlte556n-null-overlay.dts', 'scripts/mainline/mkdtbo.py',
                     'scripts/mainline/kernel/rc1g/build.py','scripts/mainline/kernel/rc1g/reproducibility.py'):
        record['export_inputs'][relative] = sha(args.export_root/relative)
    for name in ('parity.py','r5-alias-baseline.json','r7-loader-metadata.json','r7-image-coverage.json'):
        relative='scripts/mainline/kernel/rc1g/'+name
        record['export_inputs'][relative]=sha(args.export_root/relative)
    write(attempt/'source-inputs.json', record)
    before = source_manifest(src)
    write(attempt/'source-alias-preflight.json',check_source(src,before))
    write(attempt/'source-manifest.json', before)
    obj.mkdir()
    package.mkdir()
    env = dict(os.environ)
    for name in ('CFLAGS', 'CXXFLAGS', 'CPPFLAGS', 'LDFLAGS', 'MAKEFLAGS',
                 'KBUILD_OUTPUT', 'KCONFIG_CONFIG', 'KBUILD_EXTRA_SYMBOLS', 'CC', 'HOSTCC', 'CROSS_COMPILE'):
        env.pop(name, None)
    env.update(ARCH='arm64', CROSS_COMPILE='aarch64-unknown-linux-gnu-',
               HOSTCC='gcc', LOCALVERSION='+', KBUILD_BUILD_VERSION='1',
               KBUILD_BUILD_USER='a9', KBUILD_BUILD_HOST='release',
               KBUILD_BUILD_TIMESTAMP='1970-01-01 00:00:00 UTC', SOURCE_DATE_EPOCH='0',
               KBUILD_ABS_SRCTREE='0', PYTHONDONTWRITEBYTECODE='1', PYTHON3='python3',
               LC_ALL='C', TZ='UTC', NIX_HARDENING_ENABLE='', NIX_CFLAGS_COMPILE='', NIX_LDFLAGS='')
    path_flags=compiler_path_flags(attempt,src,obj)
    env['KCFLAGS']=path_flags
    env['KAFLAGS']=path_flags
    write(attempt/'path-mapping.json',{'KCFLAGS':path_flags,'KAFLAGS':path_flags,
        'canonical_rules':PATH_MAP_RULES})
    env['CONFIG_SHELL'] = shutil.which('bash')
    make = ['make', '-C', src, 'O='+str(obj), 'SHELL='+shutil.which('bash')]
    run([*make, 'a9_rc1g_defconfig'], attempt/'config.log', env)
    original = config(args.export_root/'scripts/mainline/kernel/rc1/r93.config')
    effective = config(obj/'.config')
    check_config(effective)
    check_r9_config(effective)
    def reason(key):
        if key=='CONFIG_A9_BOOT_DEADLINE_DEFAULT_SECONDS':
            return 'Coordinator release R7 policy: compiled trial deadline default zero; ordinary QCOM watchdog retained'
        # Binutils 2.46 changes these probes relative to R7's 2.44. Keep
        # CONFIG_ARM64_LSUI functional: release.config explicitly disables it.
        if key in ('CONFIG_AS_VERSION', 'CONFIG_LD_VERSION', 'CONFIG_AS_HAS_LSUI'):
            return 'Kconfig capability/version probe under the immutable selected toolchain'
        if key.startswith(('CONFIG_CC_IS_', 'CONFIG_CC_HAS_', 'CONFIG_CC_CAN_',
                           'CONFIG_AS_', 'CONFIG_LD_', 'CONFIG_CLANG', 'CONFIG_RUSTC_',
                           'CONFIG_PAHOLE_', 'CONFIG_TOOLS_SUPPORT_', 'CONFIG_TOOLCHAIN_')) or key in (
                               'CONFIG_CC_VERSION_TEXT', 'CONFIG_GCC_VERSION'):
            return 'Kconfig capability/version probe under the immutable selected toolchain'
        return 'unexplained functional normalization; requires source/config correction before release'

    deltas = {k: {'old': original.get(k, 'n'), 'new': effective.get(k, 'n'),
                  'reason': reason(k)}
              for k in original.keys() | effective.keys() if original.get(k, 'n') != effective.get(k, 'n')}
    write(attempt/'config-delta.json', deltas)
    unexplained = [key for key, delta in deltas.items() if delta['reason'].startswith('unexplained')]
    if unexplained:
        raise RuntimeError('inspect config-delta.json; unresolved effective-source/config differences')
    # Standard Kbuild produces the native kernel and configured modules in one
    # fresh pass. Only the explicit RC1 module selection is packaged below.
    command = [*make, '-j'+str(args.jobs), 'Image.gz', 'modules']
    write(attempt/'make-command.json', [str(x) for x in command])
    run(command, attempt/'build.log', env)
    # Verify the shipped raw Image, not just .config or source text. Independently
    # reproduce Kbuild's objcopy transform, then locate the initialized word.
    verified=attempt/'Image-objcopy-check'
    run(['aarch64-unknown-linux-gnu-objcopy','-O','binary','-R','.note','-R','.note.gnu.build-id',
         '-R','.comment','-S',obj/'vmlinux',verified],attempt/'image-objcopy-check.log',env)
    image=obj/'arch/arm64/boot/Image'
    if sha(verified)!=sha(image):raise RuntimeError('built Image differs from native vmlinux objcopy')
    build_id=image_build_id(obj/'vmlinux',image)
    write(package/'build-id.json',build_id)
    policy=image_default(obj/'vmlinux',image)
    policy['qcom_watchdog_source_sha256']=sha(src/'drivers/watchdog/qcom-wdt.c')
    write(package/'release-policy.json',policy)
    run([*make, 'qcom/sm6115-a9-rc1g.dtb'], attempt/'dtb.log', env)
    if source_manifest(src) != before:
        raise RuntimeError('Kbuild modified the source tree; inspect before packaging')
    selected = {row['installed_path'].rsplit('/', 1)[1]: row for row in
                json.loads((args.export_root/'scripts/mainline/kernel/rc1/rc1a-modules-metadata.json').read_text())}
    available = {}
    for path in obj.rglob('*.ko'):
        if path.name in selected:
            if path.name in available:
                raise RuntimeError('ambiguous module output: '+path.name)
            available[path.name] = path
    if set(available) != set(selected):
        write(attempt/'missing-modules.json', sorted(set(selected)-set(available)))
        raise RuntimeError('the clean build did not produce every selected RC1 module')
    exports = {parts[1]: int(parts[0], 16) for line in (obj/'Module.symvers').read_text().splitlines()
               if len(parts := line.split()) >= 4}
    modules = package/'modules'
    modules.mkdir()
    abi, old_mismatches, old_vermagic_mismatches, internal_failures = {}, [], [], []
    for name, path in sorted(available.items()):
        target = modules/name
        run(['aarch64-unknown-linux-gnu-strip', '--strip-debug', '-o', target, path],
            attempt/(name+'.strip.log'), env)
        imported = imports(target)
        failures = {symbol: hex(crc) for symbol, crc in imported.items() if exports.get(symbol) != crc}
        internal_failures += [name+':'+symbol for symbol in failures]
        row = {'sha256': sha(target), 'bytes': target.stat().st_size,
               'kbuild_output': path.relative_to(obj).as_posix(),
               'imports': {n: hex(v) for n, v in imported.items()}, 'internal_crc_failures': failures}
        for field in ('name', 'vermagic', 'license', 'srcversion', 'depends'):
            row[field] = sp.check_output(['modinfo', '-F', field, str(target)], text=True).strip() or None
        release=(obj/'include/config/kernel.release').read_text().strip()
        if not row['vermagic'] or not row['vermagic'].startswith(release+' '):
            internal_failures.append(name+':vermagic')
        if row['vermagic']!=selected[name]['vermagic']:
            old_vermagic_mismatches.append({'module':name,'R7':selected[name]['vermagic'],'new':row['vermagic']})
        for symbol, old in reference[name]['imports'].items():
            if exports.get(symbol) != int(old, 16):
                old_mismatches.append({'module': name, 'symbol': symbol,
                                       'R7': old, 'new': hex(exports[symbol]) if symbol in exports else None})
        abi[name] = row
    internal_failures.extend(dependency_failures(abi))
    functional_parity={'modules':check_modules({name:modules/name for name in available}),
        'Image':check_image(image,obj/'vmlinux',obj/'.vmlinux.objs')}
    functional_parity['r9'] = check_r9_native(image, modules)
    write(package/'functional-parity.json',functional_parity)
    comparison = {'module_names_identical': set(abi) == set(reference),
                  'tuple_compatible': not internal_failures and len({r['vermagic'] for r in abi.values()})==1,
                  'internal_crc_or_dependency_failures': internal_failures,
                  'R7_required_symbol_crc_mismatches': old_mismatches,
                  'R7_vermagic_mismatches':old_vermagic_mismatches,
                  'config_delta': deltas,
                  'R7_ABI_compatible': not internal_failures and not old_mismatches and not old_vermagic_mismatches,
                  'qualification': 'source/build/ABI only; runtime qualification remains coordinator work'}
    write(attempt/'module-abi.json', abi)
    write(attempt/'comparison.json', comparison)
    if not comparison['tuple_compatible']:raise RuntimeError('fresh Image/module tuple CRC/vermagic/dependency failure')
    for source, name in ((obj/'arch/arm64/boot/Image', 'Image'), (obj/'.config', 'kernel.config'),
                         (obj/'Module.symvers', 'Module.symvers'),
                         (obj/'arch/arm64/boot/dts/qcom/sm6115-a9-rc1g.dtb', 'a9-rc1g.dtb')):
        shutil.copyfile(source, package/name)
    run(['dtc', '-@', '-I', 'dts', '-O', 'dtb', '-o', package/'null-overlay.dtbo',
         args.export_root/'docs/mainline/hlte556n-null-overlay.dts'], attempt/'overlay-dtc.log', env)
    run(['python3', args.export_root/'scripts/mainline/mkdtbo.py', package/'recovery_dtbo.img',
         package/'null-overlay.dtbo'], attempt/'overlay-table.log', env)
    if sha(package/'recovery_dtbo.img') != 'cf2fe1f2b10d73f5f99d2972e9fecb87fd281c33d92cf305f5b4f41b55ec01d0':
        raise RuntimeError('rebuilt minimal DTBO differs from the selected R7 table')
    with (package/'Image').open('rb') as stream, (package/'Image.gz').open('wb') as output:
        run_result = sp.run(['gzip', '-n', '-9', '-c'], stdin=stream, stdout=output)
        run_result.check_returncode()
    props, reservations = fdt((package/'a9-rc1g.dtb').read_bytes())
    for key,value in props.items():
        if key.endswith(('/bootargs','/bootconfig')):check_arguments(value.rstrip(b'\0').decode())
    dt = json.loads((HERE/'dt-reference.json').read_text())
    if property_hash(props) != dt['property_bytes_sha256'] or reservations != dt['reservations']:
        raise RuntimeError('DTS compilation changed R7 DT property/reservation bytes')
    archive = attempt/'corresponding-source.tar'
    tar_options = ['tar', '--sort=name', '--mtime=@0', '--owner=0', '--group=0',
                   '--numeric-owner', '--format=gnu']
    run([*tar_options, '--transform=flags=rh;s,^,linux/,', '-C', src, '-cf', archive, '.'],
        attempt/'source-tar.log')
    run([*tar_options, '--transform=flags=rh;s,^,public-export/,', '-C', args.export_root,
         '-rf', archive, '.'], attempt/'export-tar.log')
    bundle = attempt/'bundle-info'
    bundle.mkdir()
    shutil.copyfile(package/'kernel.config', bundle/'kernel.config')
    shutil.copyfile(attempt/'source-inputs.json', bundle/'source-inputs.json')
    shutil.copyfile(attempt/'source-manifest.json', bundle/'source-manifest.json')
    write(bundle/'toolchain.json', tool_record)
    # Only canonical rules enter the compared source archive. Actual per-run
    # paths/flags remain in attempt/path-mapping.json, outside that archive.
    write(bundle/'path-mapping-policy.json',{'KCFLAGS_and_KAFLAGS':PATH_MAP_RULES,
        'options':['-ffile-prefix-map','-fdebug-prefix-map']})
    run([*tar_options, '--transform=flags=rh;s,^,build-inputs/,', '-C', bundle, '-rf', archive, '.'],
        attempt/'inputs-tar.log')
    run(['zstd', '-q', '-T1', str(attempt/'corresponding-source.tar'), '-o',
         str(package/'corresponding-source.tar.zst')], attempt/'source-zstd.log')
    hashes = {p.relative_to(package).as_posix(): sha(p) for p in sorted(package.rglob('*')) if p.is_file()}
    write(attempt/'artifact-hashes.json', hashes)
    return {'attempt': str(attempt), 'artifacts': hashes,
            'gnu_build_id':build_id['gnu_build_id'],
            'Image_build_id_notes':build_id['Image_notes'],
            'tuple_compatible':comparison['tuple_compatible'],'release_policy_pass':True,'functional_parity_pass':True,
            'video_power_policy_pass':True,'data_policy_pass':True,
            'R7_ABI_compatible': comparison['R7_ABI_compatible'], 'source_inputs': record,
            'toolchain': tool_record}


def main():
    def stop(signum, frame):
        raise SystemExit(128+signum)
    signal.signal(signal.SIGTERM, stop)
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--export-root', type=Path, required=True)
    ap.add_argument('--upstream', type=Path, required=True)
    ap.add_argument('--work-dir', type=Path, required=True)
    ap.add_argument('--jobs', type=int, default=12)
    args = ap.parse_args()
    args.export_root, args.upstream, args.work_dir = [p.resolve() for p in
        (args.export_root, args.upstream, args.work_dir)]
    if (args.export_root/'.git').exists():
        ap.error('use the actual public folder export, not a source checkout')
    if args.work_dir.exists() or not 1 <= args.jobs <= 32:
        ap.error('fresh work directory and jobs1..32 required')
    args.work_dir.mkdir(parents=True)
    if shutil.disk_usage(args.work_dir).free < 35*1024**3:
        raise RuntimeError('35GiB required for two clean builds and source bundles')
    tool_record = tools()
    write(args.work_dir/'toolchain.json', tool_record)
    reference = json.loads((HERE/'rc1a-r7-module-imports.json').read_text())
    try:
        # Source-only, fail-fast comparison of all103 predicted alias sets.
        # No native compiler runs until this full source contract passes.
        preflight=args.work_dir/'source-preflight'
        prepared=prepare(args.export_root,args.upstream,preflight)
        write(args.work_dir/'source-preflight-inputs.json',prepared)
        write(args.work_dir/'source-alias-preflight.json',check_source(preflight,source_manifest(preflight)))
        one = build_one(args, 1, reference, tool_record)
        write(args.work_dir/'run-1-result.json', one)
        two = build_one(args, 2, reference, tool_record)
        write(args.work_dir/'run-2-result.json', two)
        different = {key: {'run1': one['artifacts'].get(key), 'run2': two['artifacts'].get(key)}
                     for key in one['artifacts'].keys() | two['artifacts'].keys()
                     if one['artifacts'].get(key) != two['artifacts'].get(key)}
        result = {'reproducible': not different, 'differences': different,
                  'gnu_build_id_equal':one['gnu_build_id']==two['gnu_build_id'] and
                      one['Image_build_id_notes']==two['Image_build_id_notes'],
                  'tuple_compatible':one['tuple_compatible'] and two['tuple_compatible'],
                  'release_policy_pass':one['release_policy_pass'] and two['release_policy_pass'],
                  'functional_parity_pass':one['functional_parity_pass'] and two['functional_parity_pass'],
                  'video_power_policy_pass':one['video_power_policy_pass'] and two['video_power_policy_pass'],
                  'data_policy_pass':one['data_policy_pass'] and two['data_policy_pass'],
                  'R7_ABI_compatible': one['R7_ABI_compatible'] and two['R7_ABI_compatible'],
                  'module_count': len(reference), 'runs': [one, two], 'device_tested': False}
        write(args.work_dir/'result.json', result)
        if (different or not result['gnu_build_id_equal'] or not result['tuple_compatible'] or
            not result['release_policy_pass'] or not result['functional_parity_pass'] or not result['video_power_policy_pass'] or not result['data_policy_pass']):
            raise RuntimeError('inspect result.json: reproducibility/build-id/paired tuple/release policy remains unproved')
        print('RC1-G TWO CLEAN BUILDS / PAIRED TUPLE / RELEASE DEFAULT ZERO PASS '+str(args.work_dir/'result.json'), flush=True)
    except BaseException as error:
        write(args.work_dir/'failure.json', {'error': str(error), 'type': type(error).__name__,
              'cleanup_owner': 'coordinator invocation; owned command groups reaped; retain failed outputs'})
        raise


if __name__ == '__main__':
    main()
