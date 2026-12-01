# SPDX-License-Identifier: Apache-2.0
"""Pure command/manifest input fixtures; no Ninja, compiler, container or lock."""
import json
import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import native_closure as closure


class Closure(unittest.TestCase):
    def fixture(self):
        source = b'import sys\n'
        header = b'generic UAPI\n'
        script = 'external/example/gen.py'
        manifest = 'out/gen.sbox.textproto'
        policy = {'require_bootctrl':True, 'uapi_headers':[{'path':'bionic/header.h','sha256':closure.sha(header)}],
                  'scripts':{script:{'sha256':closure.sha(source)}}}
        body = {'bionic/header.h':header, script:source}
        command = '__SBOX_SANDBOX_DIR__/tools/src/' + script + ' input out'
        def text(command=command, copied=True):
            return ('commands: {\n' + (('copy_before: { from: '+json.dumps(script)+' to: '+json.dumps('tools/src/'+script)+' }\n') if copied else '') +
                    'command: '+json.dumps(command)+'\n}\n').encode()
        body[manifest] = text()
        gpt = ['clang++ -c '+name+' -o out/libgptutils.qti/'+name+'.o -D_BSG_FRAMEWORK_KERNEL_HEADERS -isystem bionic/libc/kernel/uapi'
               for name in ('gpt-utils.cpp','recovery-ufs-bsg.cpp')]
        commands = '\n'.join(gpt + ['sbox --sandbox-path out/tmp --manifest '+manifest])+'\n'
        return policy, body, commands, manifest, text

    def test_declared_script_generic_uapi_and_generated_python_data(self):
        p,b,c,m,_ = self.fixture()
        result = closure.audit(c+'cp data/example.py out/example.py\n',p,b.__getitem__)
        self.assertEqual(result['status'],'PASS')
        self.assertEqual(result['sandbox_count'],1)
        self.assertEqual(set(result['reviewed_scripts']),{'external/example/gen.py'})

    def test_lineage_generator_cannot_be_hidden_by_cached_headers(self):
        p,b,c,m,_ = self.fixture()
        result = closure.audit(c+'sbox generated_kernel_includes/gen/.dummy_dep\n',p,b.__getitem__)
        self.assertEqual(result['status'],'FAIL')
        self.assertTrue(any('Lineage' in row['reason'] for row in result['errors']))

    def test_undeclared_sandbox_tool_and_script_fail(self):
        p,b,c,m,text = self.fixture()
        for command in ['__SBOX_SANDBOX_DIR__/tools/out/bin/missing input output',
                        '__SBOX_SANDBOX_DIR__/tools/src/external/example/gen.py input output']:
            b[m] = text(command,False)
            self.assertEqual(closure.audit(c,p,b.__getitem__)['status'],'FAIL')

    def test_changed_source_or_uapi_hash_refuses(self):
        p,b,c,m,_ = self.fixture();b['bionic/header.h'] = b'changed'
        with self.assertRaisesRegex(ValueError,'pinned source'):closure.audit(c,p,b.__getitem__)
        p,b,c,m,_ = self.fixture();b['external/example/gen.py'] = b'changed'
        with self.assertRaisesRegex(ValueError,'pinned source'):closure.audit(c,p,b.__getitem__)

    def test_changed_bsg_flags_and_unknown_raw_script_refuse(self):
        p,b,c,m,_ = self.fixture()
        for changed in [c.replace('-D_BSG_FRAMEWORK_KERNEL_HEADERS',''),c+'external/unknown/helper.sh\n',
                        c.replace('-D_BSG_FRAMEWORK_KERNEL_HEADERS','-D_BSG_FRAMEWORK_KERNEL_HEADERS -D_GENERIC_KERNEL_HEADERS')]:
            self.assertEqual(closure.audit(changed,p,b.__getitem__)['status'],'FAIL')

    def test_shell_quoting_execution_positions_and_empty_closure(self):
        self.assertEqual(closure.scripts('envvalue="semi;colon" bash -c "python3 -B external/tool.py \'value;with;semicolons\'"'),['external/tool.py'])
        self.assertEqual(closure.scripts('cp "source.py" "output.py"'),[])
        self.assertEqual(closure.scripts('MODE=one external/helper.sh input output'),['external/helper.sh'])
        p,b,_,_,_ = self.fixture()
        self.assertEqual(closure.audit('',p,b.__getitem__)['status'],'FAIL')

    def test_minijail_cannot_switch_to_undeclared_compiler_mode(self):
        p,b,c,m,_ = self.fixture()
        src='external/minijail/gen_constants.sh';script=b'preprocessed input helper\n'
        p['scripts']={src:{'sha256':closure.sha(script)}};b[src]=script
        prefix='__SBOX_SANDBOX_DIR__/tools/src/'+src
        command=prefix+' __SBOX_SANDBOX_DIR__/out/soong/.intermediates/external/minijail/input.o __SBOX_SANDBOX_DIR__/out/generated.c'
        def body(command):return ('commands: { copy_before: { from: '+json.dumps(src)+' to: '+json.dumps('tools/src/'+src)+' } command: '+json.dumps(command)+' }').encode()
        b[m]=body(command)
        self.assertEqual(closure.audit(c,p,b.__getitem__)['status'],'PASS')
        b[m]=body(prefix+' __SBOX_SANDBOX_DIR__/out/generated.c')
        self.assertEqual(closure.audit(c,p,b.__getitem__)['status'],'FAIL')

    def test_container_uses_qualified_staged_manifest_not_host_only_path(self):
        policy,files,commands,_,_=self.fixture()
        for row in policy['uapi_headers']:row.update(project='bionic',revision='a'*40)
        for row in policy['scripts'].values():row.update(project='external/example',revision='b'*40)
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'build';root.mkdir();stage=Path(tmp)/'stage';stage.mkdir()
            for name,data in files.items():
                path=root/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(data)
            manifest_name='out/gen.sbox.textproto';manifest_data=files[manifest_name]
            digest=hashlib.sha1(manifest_data).hexdigest();raw='out/soong/raw-test/'+digest[:2]+'/'+digest
            rawfile=root/raw;rawfile.parent.mkdir(parents=True);rawfile.write_bytes(manifest_data)
            commands='if ! cmp -s '+raw+' '+manifest_name+'; then cp '+raw+' '+manifest_name+'; fi\n'+commands
            (root/manifest_name).write_bytes(b'stale cached destination must not be read')
            tool=root/'prebuilts/build-tools/linux-x86/bin/ninja';tool.parent.mkdir(parents=True)
            tool.write_text('#!'+sys.executable+'\nimport sys\nassert sys.argv[1:4]==["-f","out/combined-lineage_a9_gsi.ninja","-t"]\nassert sys.argv[4]=="commands"\nprint('+repr(commands)+',end="")\n');tool.chmod(0o755)
            manifest=stage/'source-manifest.xml';manifest.write_text('<manifest><project name="bionic" revision="'+('a'*40)+'"/><project name="external/example" revision="'+('b'*40)+'"/></manifest>')
            policyfile=stage/'policy.json';policyfile.write_text(json.dumps(policy))
            frozen='/unmounted/frozen/native-closure-policy.json'
            plan={'root':str(root),'out_dir':'out','manifest':'/unmounted/source-manifest.xml',
                  'base_manifest_sha256':closure.sha(manifest.read_bytes()),'controls':{frozen:closure.sha(policyfile.read_bytes())},
                  'closure_policy':{'path':frozen,'sha256':closure.sha(policyfile.read_bytes())},
                  'tools':{str(tool):closure.sha(tool.read_bytes())}}
            planfile=stage/'plan.json';planfile.write_text(json.dumps(plan))
            targets=stage/'targets';targets.write_text('native-module\n');output=stage/'audit.json'
            argv=[sys.executable,'-B',closure.__file__,'--plan',str(planfile),'--targets',str(targets),
                  '--policy',str(policyfile),'--manifest',str(manifest),'--out',str(output)]
            subprocess.run(argv,check=True,capture_output=True,text=True)
            self.assertEqual(json.loads(output.read_text())['status'],'PASS')
            qualified_manifest=manifest.read_bytes()
            manifest.write_text('<manifest/>')
            refused=subprocess.run(argv,capture_output=True,text=True)
            self.assertNotEqual(refused.returncode,0)
            self.assertIn('manifest copy differs',refused.stderr)
            manifest.write_bytes(qualified_manifest);rawfile.write_bytes(b'wrong content-addressed source')
            refused=subprocess.run(argv,capture_output=True,text=True)
            self.assertNotEqual(refused.returncode,0)
            self.assertIn('raw manifest content digest differs',refused.stderr)

    def test_manifest_requires_fresh_unambiguous_write_file_producer(self):
        raw='out/soong/raw-test/aa/'+('a'*40);target='out/new.sbox.textproto'
        commands='if ! cmp -s '+raw+' '+target+'; then cp input output; fi\nsbox --manifest '+target+'\n'
        self.assertEqual(closure.manifest_sources(commands,'out'),{target:raw})
        with self.assertRaisesRegex(ValueError,'fresh manifest producer'):
            closure.manifest_sources('sbox --manifest '+target,'out')
        with self.assertRaisesRegex(ValueError,'ambiguous'):
            closure.manifest_sources(commands+'cmp -s '+raw.replace('a'*40,'b'*40)+' '+target+'\n','out')


if __name__ == '__main__':unittest.main()
