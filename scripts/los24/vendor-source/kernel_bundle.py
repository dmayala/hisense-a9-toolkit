#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""COORDINATOR ONLY: stage clean RC1-G modules/config without vendor swap.

Inputs are the successful two-pass build receipt and its named Kbuild packages,
published loader configuration, and modinfo. No old boot/vendor image is read.
"""
import argparse
import importlib.util
from pathlib import Path
import shutil
import subprocess
import sys
sys.dont_write_bytecode=True
import assemble
import inventory
import battery_module

HERE=Path(__file__).resolve().parent


def dependency_closure(graph):
    """modules.dep records transitive prerequisites; modinfo reports direct ones."""
    done={};active=set()
    def visit(name):
        if name in done:return done[name]
        if name in active:raise ValueError('cyclic native module dependency')
        if name not in graph:raise ValueError('native dependency outside selected modules')
        active.add(name);result=set()
        for dep in graph[name]:result.add(dep);result.update(visit(dep))
        active.remove(name);done[name]=result;return result
    for name in graph:visit(name)
    return done


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('build-result','source-lock','modinfo','out','reference-inventory'):p.add_argument('--'+name,type=Path,required=True)
    p.add_argument('--battery-module',type=Path,help='explicit pinned module-only battery producer specification')
    args=p.parse_args();out=assemble.fresh(args.out,host=True)
    result=assemble.load(args.build_result)
    recipe=HERE.parents[1]/'mainline/kernel/rc1g'
    # Load only our published source helper, never a producer-supplied script.
    sys.path.insert(0,str(recipe))
    spec=importlib.util.spec_from_file_location('rc1g_release_policy',recipe/'release_policy.py')
    policy=importlib.util.module_from_spec(spec);spec.loader.exec_module(policy)
    policy.check_tuple_result(result)
    for run in result['runs']:
        package=Path(run['attempt'])/'package'
        for name,digest in run['artifacts'].items():
            if inventory.sha(assemble.contained(package,name))!=digest:p.error('actual Kbuild artifact changed')
    if result['runs'][0]['artifacts']!=result['runs'][1]['artifacts']:p.error('native package identities differ')
    package=Path(result['runs'][0]['attempt'])/'package'
    policy.verify_package(package)
    selected={path.name:path for path in (package/'modules').glob('*.ko')}
    catalog=assemble.load(HERE/'producer-catalog.json')
    wanted={Path(name).name for name,row in catalog['files'].items() if row['bucket']=='RC1-G' and name.endswith('.ko')}
    if set(selected)!=wanted or len(selected)!=103:p.error('exact selected module names required')
    for name,path in selected.items():
        if result['runs'][0]['artifacts'].get('modules/'+name)!=inventory.sha(path):
            p.error('selected module absent from attested package inventory')
    if result['runs'][0]['artifacts'].get('Image.gz')!=inventory.sha(package/'Image.gz'):
        p.error('native Image.gz absent from attested package inventory')
    replacement=None
    if args.battery_module:
        selected[battery_module.NAME],replacement=battery_module.verify(assemble.load(args.battery_module),package)
    names={};dependencies={}
    for filename,path in selected.items():
        logical=subprocess.check_output([str(args.modinfo),'-F','name',str(path)],text=True).strip().replace('-','_')
        if not logical or logical in names:p.error('ambiguous native module name')
        names[logical]=filename
        dependencies[filename]=subprocess.check_output([str(args.modinfo),'-F','depends',str(path)],text=True).strip().split(',')
        if subprocess.check_output([str(args.modinfo),'-F','softdep',str(path)],text=True).strip():
            p.error('new soft dependencies require an explicit loader policy update')
    config=assemble.load(HERE/'kernel-module-config.json')
    dep_source=HERE/config['files']['vendor/lib/modules/modules.dep']['source']
    expected={}
    for line in dep_source.read_text().splitlines():
        name,sep,values=line.partition(':')
        if not sep or name in expected:p.error('invalid published flat module dependency graph')
        expected[Path(name).name]={Path(v).name for v in values.split()}
    if set(expected)-wanted or wanted-set(expected)!={'a9-sunwave.ko','dw9714p-a9.ko','pmi632-a9-torch.ko'}:
        p.error('historical dependency table coverage changed; update the explicit source policy')
    native_graph={}
    for filename,deps in dependencies.items():
        actual={names.get(value.replace('-','_'),'UNRESOLVED:'+value) for value in deps if value}
        if any(value.startswith('UNRESOLVED:') for value in actual):p.error('native dependency outside selected modules')
        native_graph[filename]=actual
    closure=dependency_closure(native_graph)
    preloads=config.get('dependency_preloads',{})
    if preloads!={'snd-soc-a9-audio.ko':['snd-soc-a9-aw87519.ko']}:
        p.error('exact published A9 card amplifier prerequisite required')
    for filename,actual in closure.items():
        required=actual|set(preloads.get(filename,[]))
        if not required<=wanted:p.error('loader prerequisite outside selected tuple')
        if filename in expected and required!=expected[filename]:
            p.error('published transitive module dependency graph differs from native Kbuild output: '+filename)
    native_graph={n:deps|set(preloads.get(n,[])) for n,deps in closure.items()}
    files={}
    def install(target,source):
        path=out/target;path.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(source,path)
        files[target]={'source':target,'sha256':inventory.sha(path),'module':Path(target).name}
    for name,path in selected.items():install('vendor/lib/modules/'+name,path)
    for target,row in config['files'].items():
        source=HERE/row['source']
        if inventory.sha(source)!=row['sha256']:p.error('published module loader configuration changed')
        install(target,source)
    # R7's flat table has only 100 rows; three later modules were never added.
    # Generate all 103 from the actual native outputs, retaining the validated
    # graph for the original rows. This is an explicit documented difference.
    target='vendor/lib/modules/modules.dep';path=out/target
    path.write_text(''.join(name+':'+(' '+' '.join(sorted(deps)) if deps else '')+'\n'
        for name,deps in sorted(native_graph.items())))
    files[target]['sha256']=inventory.sha(path)
    kernel=package/'Image.gz'
    for target in ('vendor/lib/modules/kernel-image.sha256','vendor/etc/thermal-a9.kernel-image.sha256'):
        path=out/target;path.parent.mkdir(parents=True,exist_ok=True);path.write_text(inventory.sha(kernel)+'\n')
        files[target]={'source':target,'sha256':inventory.sha(path),'module':'RC1-G Image.gz digest'}
    inventory.save(out/'receipt.json',{'schema':1,'kind':'kernel','status':'PASS','files':files,
        'provenance':{'source_lock_sha256':inventory.sha(args.source_lock),'recipe_sha256':inventory.sha(Path(__file__)),
            'native_build_receipt_sha256':inventory.sha(args.build_result),'modinfo_sha256':inventory.sha(args.modinfo),
            'battery_module_replacement':replacement,
            'loader_configuration_sha256':inventory.sha(HERE/'kernel-module-config.json')},
        'checks':'both native package digests, exact103 module names, declared dependency graph, fresh Image/module CRC/vermagic compatibility, compiled-zero release policy, R7 ABI diagnostic only, two Image-derived admission hashes',
        'paired_Image_gz_sha256':inventory.sha(kernel),'R7_ABI_compatible':result.get('R7_ABI_compatible'),
        'old_image_read':False,'device_access':False})
    inventory.save(out/'binding.json',{'kernel':{'root':str(out),'receipt':str(out/'receipt.json'),
        'receipt_sha256':inventory.sha(out/'receipt.json')}})
    reference=assemble.load(args.reference_inventory)
    if reference['image_sha256']!=inventory.REFERENCE_SHA256:p.error('exact pinned reference metadata required')
    differences={}
    for target,row in files.items():
        name=target.removeprefix('vendor/');before=assemble.logical({name:reference['files'][name]})[name]
        after=dict(before,sha256=row['sha256'],size=(out/row['source']).stat().st_size)
        if before!=after:
            differences[name]={'before':before,'after':after,
                'reason':('Explicit module-only battery transient producer, checked against paired RC1-G exports/loader contract; original Image unchanged'
                    if target=='vendor/lib/modules/'+battery_module.NAME and replacement else
                    'Exact clean RC1-G paired Image/module producer output with compiled-zero trial deadline; R7 ABI diagnostic only; admission hashes follow this Image.gz and modules.dep covers all103 selected modules (R7 listed100)')}
    inventory.save(out/'differences.json',differences)
    print('Clean RC1-G producer bundle PASS: '+str(len(files))+' files, no boot/vendor template input.')


if __name__=='__main__':main()
