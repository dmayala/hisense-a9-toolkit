#!/usr/bin/env python3
"""Five offline integration scenarios using tiny local Git repos, never the LOS tree."""
from pathlib import Path
import os
import shutil
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[2] / 'scripts/los24/integrate.sh'
BASH = shutil.which('bash') or '/etc/profiles/per-user/user/bin/bash'
ENV = dict(os.environ, GIT_AUTHOR_NAME='Fixture', GIT_AUTHOR_EMAIL='fixture@example.invalid',
           GIT_COMMITTER_NAME='Fixture', GIT_COMMITTER_EMAIL='fixture@example.invalid')


def git(path, *args):
    return subprocess.check_output(['git', '-C', str(path), '-c', 'commit.gpgsign=false',
                                    *map(str, args)], env=ENV, stderr=subprocess.PIPE, text=True).strip()


def commit(path, name, content, message='fixture'):
    target = path / name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content)
    git(path, 'add', name)
    git(path, 'commit', '-m', message)
    return git(path, 'rev-parse', 'HEAD')


class Integration(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='a9-los24-integration-test-')
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.sources = self.root / 'sources'
        self.target = self.root / 'android'
        self.target.mkdir()
        (self.target / '.build-lock').write_text('fixture-owner\n')
        self.device = self.sources / 'device'
        self.app = self.sources / 'app'
        self.framework = self.sources / 'framework'
        self.overlays = self.sources / 'overlays'
        for path, branch in ((self.device, 'integ'), (self.app, 'los24-module'), (self.framework, 'a9-base'), (self.overlays, 'a9-fonts')):
            path.mkdir(parents=True)
            git(path, 'init', '-b', branch)
        commit(self.device, 'gsi/payload.mk', 'PRODUCT_PACKAGES += A9Service a9_driver\n')
        commit(self.device, 'gsi/Android.bp', 'cc_binary { name: "a9_driver" }\n')
        commit(self.app, 'Android.bp', 'android_app { name: "A9Service" }\n')
        commit(self.device, 'overlay-eink/eink-look.mk', 'PRODUCT_PACKAGES += fonts_customization.xml FontAtkinsonOverlay\n')
        commit(self.device, 'overlay-eink/Android.bp', 'runtime_resource_overlay { name: "FontAtkinsonOverlay" }\n')
        self.obase = commit(self.overlays, 'fonts/etc/Android.bp', 'prebuilt_etc { name: "fonts_customization.xml", src: "base.xml" }\n')
        commit(self.overlays, 'fonts/etc/Android.bp', 'prebuilt_etc { name: "fonts_customization.xml", src: "a9.xml" }\n')
        self.otarget = self.target / 'packages/overlays/Lineage'
        self.otarget.parent.mkdir(parents=True)
        subprocess.run(['git', 'clone', '-q', '--no-local', str(self.overlays), str(self.otarget)], check=True)
        git(self.otarget, 'switch', '-c', 'stock-fonts', self.obase)
        self.base = commit(self.framework, 'core.txt', 'value=base\n')
        commit(self.framework, 'core.txt', 'value=patched\n')
        self.ftarget = self.target / 'frameworks/base'
        self.ftarget.parent.mkdir(parents=True)
        subprocess.run(['git', 'clone', '-q', '--no-local', str(self.framework), str(self.ftarget)], check=True)
        git(self.ftarget, 'switch', '--detach', self.base)
        self.args = ['--root', str(self.target), '--lock-owner', 'fixture-owner',
                     '--device-source', str(self.device), '--app-source', str(self.app),
                     '--framework-source', str(self.framework), '--framework-base', self.base,
                     '--overlays-source', str(self.overlays), '--overlays-base', self.obase]

    def invoke(self, *extra, rc=0):
        result = subprocess.run([BASH, str(SCRIPT), *self.args, *extra], env=ENV,
                                text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        self.assertEqual(result.returncode, rc, result.stdout)
        return result.stdout

    def source_heads(self):
        return {str(p): git(p, 'rev-parse', 'HEAD') for p in (self.device, self.app, self.framework, self.overlays)}

    def test_apply_repeat_update_and_undo(self):
        original = self.source_heads()
        self.invoke()
        applied = git(self.ftarget, 'rev-parse', 'HEAD')
        font_applied = git(self.otarget, 'rev-parse', 'HEAD')
        self.assertEqual(git(self.otarget, 'branch', '--show-current'), 'a9')
        self.assertIn('a9.xml', (self.otarget / 'fonts/etc/Android.bp').read_text())
        self.assertEqual(git(self.ftarget, 'branch', '--show-current'), 'a9')
        self.assertEqual((self.ftarget / 'core.txt').read_text(), 'value=patched\n')
        self.assertIn('Already integrated', self.invoke())
        self.assertEqual(git(self.ftarget, 'rev-parse', 'HEAD'), applied)
        commit(self.app, 'app-update.txt', 'new app branch head\n')
        self.invoke()
        self.assertTrue((self.target / 'packages/apps/A9Service/app-update.txt').is_file())
        self.assertEqual(git(self.ftarget, 'rev-parse', 'HEAD'), applied)
        self.assertEqual(git(self.otarget, 'rev-parse', 'HEAD'), font_applied)
        commit(self.overlays, 'font-update.txt', 'second font change\n')
        commit(self.framework, 'extra.txt', 'second patch\n')
        commit(self.device, 'parts/parts.mk', 'PRODUCT_PACKAGES += A9Parts\n')
        commit(self.device, 'parts/Android.bp', 'android_app { name: "A9Parts" }\n')
        heads = self.source_heads()
        self.invoke()
        self.assertTrue((self.ftarget / 'extra.txt').is_file())
        self.assertTrue((self.otarget / 'font-update.txt').is_file())
        self.assertNotEqual(git(self.ftarget, 'rev-parse', 'HEAD'), applied)
        self.assertEqual(self.source_heads(), heads)
        self.invoke('--undo')
        self.assertEqual(git(self.ftarget, 'rev-parse', 'HEAD'), self.base)
        self.assertEqual(git(self.ftarget, 'branch', '--show-current'), '')
        self.assertEqual(git(self.otarget, 'rev-parse', 'HEAD'), self.obase)
        self.assertEqual(git(self.otarget, 'branch', '--show-current'), 'stock-fonts')
        self.assertEqual(git(self.otarget, 'show-ref', '--verify', 'refs/heads/stock-fonts').split()[0], self.obase)
        font_branch = subprocess.run(['git', '-C', str(self.otarget), 'show-ref', '--verify', '--quiet', 'refs/heads/a9'])
        self.assertEqual(font_branch.returncode, 1)
        self.assertFalse((self.target / 'device/hisense/hlte556n').exists())
        self.assertFalse((self.target / 'packages/apps/A9Service').exists())
        self.assertFalse((self.target / '.a9-los24-integration.json').exists())
        no_branch = subprocess.run(['git', '-C', str(self.ftarget), 'show-ref', '--verify',
                                    '--quiet', 'refs/heads/a9'])
        self.assertEqual(no_branch.returncode, 1)
        self.assertEqual((self.target / '.build-lock').read_text(), 'fixture-owner\n')
        self.assertEqual(self.source_heads(), heads)
        self.assertNotEqual(original[str(self.app)], heads[str(self.app)])

    def test_framework_conflict_leaves_original_checkouts(self):
        changed = commit(self.ftarget, 'core.txt', 'value=target-change\n')
        sources = self.source_heads()
        self.assertIn('conflict', self.invoke(rc=1))
        self.assertEqual(git(self.ftarget, 'rev-parse', 'HEAD'), changed)
        self.assertFalse((self.target / 'device/hisense/hlte556n').exists())
        self.assertFalse((self.target / '.a9-los24-integration.json').exists())
        self.assertFalse(list(self.target.glob('.a9-los24-stage-*')))
        self.assertEqual(git(self.ftarget, 'status', '--porcelain'), '')
        self.assertEqual(self.source_heads(), sources)
        # A font conflict also occurs only in a temporary staging worktree.
        git(self.ftarget, 'switch', '--detach', self.base)
        font_changed = commit(self.otarget, 'fonts/etc/Android.bp', 'target-only font edit\n')
        self.assertIn('overlays cherry-pick conflict', self.invoke(rc=1))
        self.assertEqual(git(self.otarget, 'rev-parse', 'HEAD'), font_changed)
        self.assertEqual(git(self.ftarget, 'rev-parse', 'HEAD'), self.base)
        self.assertFalse((self.target / '.a9-los24-integration.json').exists())
        self.assertFalse(list(self.target.glob('.a9-los24-stage-*')))
        self.assertEqual(self.source_heads(), sources)

    def test_dirty_or_external_changes_are_preserved(self):
        self.invoke()
        p = self.otarget / 'fonts/etc/Android.bp'
        p.write_text('user work\n')
        self.assertIn('local changes', self.invoke('--undo', rc=1))
        self.assertEqual(p.read_text(), 'user work\n')
        git(self.otarget, 'add', 'fonts/etc/Android.bp')
        git(self.otarget, 'commit', '-m', 'external work')
        external = git(self.otarget, 'rev-parse', 'HEAD')
        self.assertIn('outside this integration', self.invoke(rc=1))
        self.assertEqual(git(self.otarget, 'rev-parse', 'HEAD'), external)

    def test_wrong_lock_owner_refuses_before_changes(self):
        (self.target / '.build-lock').write_text('another-owner\n')
        self.assertIn('another owner', self.invoke(rc=1))
        self.assertEqual(git(self.ftarget, 'rev-parse', 'HEAD'), self.base)
        self.assertFalse((self.target / 'device/hisense/hlte556n').exists())

    def test_missing_module_and_existing_repo_restore(self):
        app_target = self.target / 'packages/apps/A9Service'
        app_target.parent.mkdir(parents=True)
        subprocess.run(['git', 'clone', '-q', '--no-local', str(self.app), str(app_target)], check=True)
        old = git(app_target, 'rev-parse', 'HEAD')
        original_branch = git(app_target, 'branch', '--show-current')
        commit(self.app, 'extra.txt', 'new source head\n')
        commit(self.device, 'parts/parts.mk', 'PRODUCT_PACKAGES += MissingParts\n')
        self.assertIn('MISSING MODULE: MissingParts', self.invoke(rc=2))
        self.assertTrue((app_target / 'extra.txt').exists())
        self.invoke('--undo')
        self.assertEqual(git(app_target, 'rev-parse', 'HEAD'), old)
        self.assertEqual(git(app_target, 'branch', '--show-current'), original_branch)
        self.assertFalse((app_target / 'extra.txt').exists())
        # Old first-image journals must still undo without touching an unmanaged overlay repo.
        import json
        self.invoke(rc=2)  # MissingParts remains intentional.
        state_path = self.target / '.a9-los24-integration.json'
        journal = json.loads(state_path.read_text())
        overlay_state = journal['repos'].pop('overlays')
        candidate = git(self.otarget, 'rev-parse', 'HEAD')
        git(self.otarget, 'switch', overlay_state['original']['branch'])
        git(self.otarget, 'update-ref', '-d', 'refs/heads/a9', candidate)
        journal['version'] = 1
        journal['a9_allowed'] = journal['a9_allowed']['framework']
        state_path.write_text(json.dumps(journal))
        self.assertIn('managed repository set changed', self.invoke(rc=1))
        self.invoke('--undo')
        self.assertEqual(git(self.otarget, 'branch', '--show-current'), 'stock-fonts')
        self.assertEqual(git(self.otarget, 'rev-parse', 'HEAD'), self.obase)
        self.assertFalse((self.target / '.a9-los24-integration.json').exists())


if __name__ == '__main__':
    unittest.main(verbosity=2)
