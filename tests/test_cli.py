import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / 'skills' / 'dev-env' / 'scripts'
sys.path.insert(0, str(SCRIPTS))
SPEC = importlib.util.spec_from_file_location('dev_env', SCRIPTS / 'dev_env.py')
dev_env = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(dev_env)


class DevEnvTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory(prefix='dev-env-test-')
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()
        self.root = self.base / 'storage with spaces'
        self.project = self.base / 'sample project'
        self.project.mkdir()
        self.env = {**os.environ, 'DEV_ENV_ROOT': str(self.root)}

    def cli(self, *args, success=True, skill=False):
        folder = SCRIPTS if skill else REPO
        launcher = [str(folder / ('dev-env.cmd' if os.name == 'nt' else 'dev-env'))]
        if skill and os.name != 'nt':
            launcher.insert(0, 'sh')
        result = subprocess.run([*launcher, *args], cwd=self.project, env=self.env,
                                capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=150)
        self.assertEqual(result.returncode == 0, success, result.stdout + result.stderr)
        return result.stdout + result.stderr

    def package(self, **options):
        (self.project / 'package.json').write_text(json.dumps({'name': 'dev-env-probe', **options}), encoding='utf-8')

    def test_default_root_and_read_only_plan(self):
        (self.project / 'requirements.txt').touch()
        self.env.pop('DEV_ENV_ROOT')
        self.env.update(HOME=str(self.base), LOCALAPPDATA=str(self.base / 'local app data'),
                        XDG_DATA_HOME=str(self.base / 'xdg data'))
        if os.name == 'nt':
            expected = self.base / 'local app data' / 'DevEnv'
        elif sys.platform == 'darwin':
            expected = self.base / 'Library' / 'Application Support' / 'DevEnv'
        else:
            expected = self.base / 'xdg data' / 'dev-env'
        self.assertIn(str(expected / 'python'), self.cli('plan', skill=True))
        self.assertFalse(expected.exists())

    def test_python_run_clean_and_rebuild(self):
        (self.project / 'requirements.txt').write_text('idna==3.10\n', encoding='utf-8')
        probe = self.project / 'probe.py'
        probe.write_text('import idna, sys\nassert idna.__version__ == "3.10"\nprint(sys.prefix)\n', encoding='utf-8')
        self.assertIn(str(self.root / 'python'), self.cli('run', '--', 'python', 'probe.py'))
        venv, = (self.root / 'python').glob('*/.venv')
        self.cli('clean')
        self.assertTrue(venv.is_dir())
        self.cli('clean', '--apply')
        self.assertFalse(venv.exists())
        self.assertTrue(probe.is_file())
        self.assertIn(str(venv), self.cli('run', '--', 'python', 'probe.py', skill=True))

    def test_npm_link_ownership_and_reinstall(self):
        self.package(dependencies={'is-number': '7.0.0'})
        probe = self.project / 'probe.js'
        probe.write_text("if (!require('is-number')(42)) process.exit(1);\n", encoding='utf-8')
        self.cli('run', '--', 'node', 'probe.js')
        modules = self.project / 'node_modules'
        target = modules.resolve(strict=True)
        self.assertTrue(dev_env.is_dependency_link(modules))
        self.assertTrue(target.is_relative_to(self.root / 'node'))
        self.cli('sync')
        self.assertEqual(modules.resolve(strict=True), target)

        unmanaged = self.base / 'unmanaged'
        unmanaged.mkdir()
        sentinel = unmanaged / 'keep.txt'
        sentinel.touch()
        dev_env.remove_dependency_link(modules)
        dev_env.make_dependency_link(modules, unmanaged)
        self.assertIn('Unmanaged dependency folder', self.cli('clean', '--apply', success=False))
        self.assertTrue(sentinel.is_file())
        self.assertTrue(target.is_dir())
        dev_env.remove_dependency_link(modules)
        dev_env.make_dependency_link(modules, target)
        self.cli('clean', '--apply', skill=True)
        self.assertFalse(os.path.lexists(modules))
        self.assertFalse(target.exists())

    def test_pnpm_install_and_clean(self):
        self.package(packageManager='pnpm@12.30.1', dependencies={'is-number': '7.0.0'})
        (self.project / 'probe.js').write_text("if (!require('is-number')(42)) process.exit(1);\n", encoding='utf-8')
        self.cli('run', '--', 'node', 'probe.js')
        dependency = self.project / 'node_modules' / 'is-number'
        self.assertTrue(dependency.resolve(strict=True).is_relative_to(self.root / 'node'))
        self.cli('clean', '--apply')
        self.assertFalse(os.path.lexists(dependency))
        self.assertTrue((self.project / 'pnpm-lock.yaml').is_file())

    @unittest.skipIf(os.name == 'nt', 'POSIX npm uses relative symlinks for local packages')
    def test_local_npm_package_added_to_external_install(self):
        self.package(dependencies={'is-number': '7.0.0'})
        library = self.base / 'local-library'
        library.mkdir()
        (library / 'package.json').write_text('{"name":"local-library","version":"1.0.0"}', encoding='utf-8')
        (library / 'index.js').write_text('module.exports = 42;\n', encoding='utf-8')
        (self.project / 'probe.js').write_text("if (require('local-library') !== 42) process.exit(1);\n", encoding='utf-8')
        self.cli('add', '--', '../local-library')
        modules = self.project / 'node_modules'
        self.assertFalse(modules.is_symlink())
        self.cli('run', '--', 'node', 'probe.js')
        self.cli('clean', '--apply')
        self.assertTrue((library / 'index.js').is_file())

    def test_lock_excludes_other_processes(self):
        (self.project / 'requirements.txt').touch()
        with dev_env.Environment(self.root, self.project).locked():
            self.assertIn('already running or being managed', self.cli('sync', success=False))


if __name__ == '__main__':
    unittest.main()
