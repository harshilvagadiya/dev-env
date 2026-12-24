"""Exercise native adapter contracts without requiring every tool on PATH."""

from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'skills' / 'dev-env' / 'scripts'))

import dev_env
from dev_env_adapters import ADAPTERS, install_args, native_command


class AdapterTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory(prefix='dev-env-native-')
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()
        self.project = self.base / 'mixed project'
        self.project.mkdir()
        self.storage = self.base / 'central storage'

    def cli(self, *args):
        stream = io.StringIO()
        with redirect_stdout(stream):
            dev_env.main(['--root', str(self.storage), *args])
        return stream.getvalue()

    def write(self, relative, text=''):
        path = self.project / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')
        return path

    def test_manifest_discovery_and_read_only_plan(self):
        fixtures = {
            'Cargo.toml': '[package]\nname = "example"',
            'api/go.mod': 'module example.org/api',
            'frontend/package.json': '{"packageManager":"yarn@4.9.0","dependencies":{"react":"^19"}}',
            'apps/site/composer.json': '{}',
            'apps/mobile/pubspec.yaml': 'dependencies:\n  flutter:\n    sdk: flutter\n',
            'apps/ruby/Gemfile': 'source "https://rubygems.org"\n',
            'apps/dotnet/App.csproj': '<Project />',
            'apps/jvm/pom.xml': '<project />',
            'apps/gradle/settings.gradle.kts': '',
            'apps/swift/Package.swift': '',
            'apps/mix/mix.exs': '',
            'apps/bun/bun.lock': '',
            'apps/bun/package.json': '{}',
            'apps/deno/deno.jsonc': '{}',
            'apps/dart/pubspec.yaml': 'name: app\n',
            'apps/conan/conanfile.txt': '[requires]\n',
            'apps/vcpkg/vcpkg.json': '{"dependencies":[]}',
        }
        for name, contents in fixtures.items():
            self.write(name, contents)
        output = self.cli('plan', str(self.project))
        managers = {entry['manager'] for entry in dev_env.detect_project(self.project, False)['native']}
        self.assertEqual(managers, set(ADAPTERS))
        self.assertIn('shared cache', output)
        self.assertIn('managed:', output)
        self.assertEqual(set(row['id'] for row in json.loads(self.cli('managers', '--json'))), set(managers) | {'uv', 'npm', 'pnpm'})
        self.assertFalse(self.storage.exists())

    def test_native_runs_select_compatible_tool_and_restore_stale_lock(self):
        self.write('Cargo.toml', '[package]\nname = "example"')
        lockfile = self.write('Cargo.lock', 'version = 4\n')
        self.write('go.mod', 'module example.org/project')
        with patch('dev_env_native.run_command') as command:
            self.cli('run', str(self.project), '--', 'cargo', 'run')
            self.assertEqual([list(call.args[0]) for call in command.call_args_list],
                             [['cargo', 'fetch', '--locked'], ['cargo', 'run']])
            env = command.call_args.args[2]
            target = Path(env['CARGO_TARGET_DIR'])
            self.assertTrue(target.is_relative_to(self.storage / 'cargo'))
            self.assertEqual(Path(env['CARGO_HOME']), self.storage / 'cache' / 'cargo')
            self.assertNotIn('GOCACHE', env)
            command.reset_mock()
            self.cli('run', str(self.project), '--', 'cargo', 'run')
            self.assertEqual(command.call_count, 1)
            command.reset_mock()
            lockfile.write_text('version = 4\n# updated\n', encoding='utf-8')
            self.cli('run', str(self.project), '--', 'cargo', 'run')
            self.assertEqual([list(call.args[0]) for call in command.call_args_list],
                             [['cargo', 'fetch', '--locked'], ['cargo', 'run']])
            command.reset_mock()
            self.cli('run', str(self.project), '--', 'cargo', 'run')
            self.assertEqual(command.call_count, 1)
            self.assertTrue(target.is_dir())
            self.cli('clean', str(self.project))
            self.assertTrue(target.is_dir())
            self.cli('clean', str(self.project), '--apply')
            self.assertFalse(target.exists())
            self.assertTrue((self.storage / 'cache' / 'cargo').is_dir())
            self.assertTrue(lockfile.is_file())

    def test_failed_install_retries_when_the_project_runs_again(self):
        self.write('go.mod', 'module example.org/project')
        with patch('dev_env_native.run_command', side_effect=ValueError('download failed')):
            with self.assertRaisesRegex(ValueError, 'download failed'):
                self.cli('sync', str(self.project))
        with patch('dev_env_native.run_command') as command:
            self.cli('run', str(self.project), '--', 'go', 'run', '.')
        self.assertEqual([list(call.args[0]) for call in command.call_args_list],
                         [['go', 'mod', 'download', 'all'], ['go', 'run', '.']])

    def test_native_cleanup_does_not_delete_unowned_content(self):
        self.write('Cargo.toml', '[package]\nname = "example"')
        with patch('dev_env_native.run_command'):
            self.cli('sync', str(self.project))
        home, = (self.storage / 'cargo').iterdir()
        (home / '.dev-env-owner').unlink()
        keep = home / 'target' / 'user-file.txt'
        keep.touch()
        with self.assertRaisesRegex(ValueError, 'Unmanaged install'):
            self.cli('clean', str(self.project), '--apply')
        self.assertTrue(keep.is_file())

    def test_targeted_cleanup_leaves_unstarted_package_managers_alone(self):
        self.write('Cargo.toml', '[package]\nname = "example"')
        self.write('package.json', '{"dependencies":{"is-number":"7.0.0"}}')
        sentinel = self.write('node_modules/personal-file', 'leave this alone')
        with patch('dev_env_native.run_command'):
            self.cli('sync', str(self.project), '--manager', 'cargo')
        self.cli('clean', str(self.project), '--apply')
        self.assertTrue(sentinel.is_file())

    def test_native_only_add_and_existing_python_state(self):
        self.write('composer.json', '{}')
        with patch('dev_env_native.run_command') as command:
            self.cli('add', str(self.project), '--', 'psr/log')
            self.assertEqual(list(command.call_args.args[0]), ['composer', 'require', '--no-interaction', 'psr/log'])
        self.cli('clean', str(self.project), '--apply')
        self.write('requirements.txt')
        old_plan = dev_env.detect_project(self.project, False)
        old_plan.pop('native')
        old_plan['fingerprint'] = 'old-python-state'
        new = dev_env.detect_project(self.project, False)
        dev_env.retain_install_state(new, old_plan)
        self.assertEqual(new['fingerprint'], 'old-python-state')
        self.assertEqual(new['native'][0]['manager'], 'composer')

    def test_locked_install_flags_and_swift_option_placement(self):
        self.write('package.json', '{"packageManager":"yarn@4.9.0"}')
        self.write('yarn.lock', '__metadata:')
        self.assertIn('--immutable', install_args(ADAPTERS['yarn'], self.project))
        self.write('package.json', '{"packageManager":"yarn@1.22.22"}')
        self.assertIn('--frozen-lockfile', install_args(ADAPTERS['yarn'], self.project))
        for tool, file, flag in (('bun', 'bun.lock', '--frozen-lockfile'), ('deno', 'deno.lock', '--frozen'),
                                 ('nuget', 'packages.lock.json', '--locked-mode')):
            self.assertNotIn(flag, install_args(ADAPTERS[tool], self.project))
            self.write(file)
            self.assertIn(flag, install_args(ADAPTERS[tool], self.project))
        self.assertEqual(native_command(ADAPTERS['swiftpm'], ['swift', 'package', 'resolve'], self.project,
                                        ['--scratch-path', 'spaces here']),
                         ['swift', 'package', '--scratch-path', 'spaces here', 'resolve'])
        self.assertEqual(native_command(ADAPTERS['conan'], ['conan', 'install', '.'], self.project,
                                        ['--output-folder', 'spaces here']),
                         ['conan', 'install', '--output-folder', 'spaces here', '.'])


if __name__ == '__main__':
    unittest.main()
