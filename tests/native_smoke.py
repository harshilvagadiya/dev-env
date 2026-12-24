"""Smoke tests that use the SDKs available on the selected CI runner."""

import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


CLI = Path(__file__).resolve().parents[1] / 'skills' / 'dev-env' / 'scripts' / 'dev_env.py'


class NativeSmoke(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory(prefix='dev-env-toolchain-')
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()
        self.storage = self.base / 'managed installs'
        self.project = self.base / 'source project'
        self.project.mkdir()

    def write(self, relative, contents):
        path = self.project / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(contents, encoding='utf-8')

    def cli(self, *arguments):
        env = {**os.environ, 'DOTNET_CLI_TELEMETRY_OPTOUT': '1', 'DOTNET_NOLOGO': '1',
               'DOTNET_CLI_HOME': str(self.base / 'dotnet home'), 'DOTNET_GENERATE_ASPNET_CERTIFICATE': 'false'}
        output = subprocess.run([sys.executable, str(CLI), '--root', str(self.storage), *arguments],
                                cwd=self.project, env=env, timeout=120, capture_output=True, text=True,
                                encoding='utf-8', errors='replace')
        self.assertEqual(output.returncode, 0, output.stdout + output.stderr)
        return output.stdout

    def test_go(self):
        self.write('go.mod', 'module example.org/dev-env-smoke\n\ngo 1.22\n\nrequire github.com/google/uuid v1.6.0\n')
        self.write('main.go', 'package main\nimport ("fmt"; "github.com/google/uuid")\n'
                   'func main() { fmt.Println(uuid.Nil.String()) }\n')
        # Load the checksums before compiling the fixture, as a project would commit them.
        self.cli('sync', '--manager', 'go')
        self.assertIn('github.com/google/uuid v1.6.0 h1:', (self.project / 'go.sum').read_text(encoding='utf-8'))
        self.assertIn('00000000-0000-0000-0000-000000000000', self.cli('run', '--', 'go', 'run', '.'))
        build, = (self.storage / 'go').glob('*/build')
        self.assertTrue(any(build.iterdir()))
        self.cli('clean', '--apply')
        self.assertFalse(build.exists())
        self.assertTrue((self.project / 'go.mod').is_file())
        self.assertTrue((self.storage / 'cache' / 'go' / 'modules').is_dir())

    def test_cargo(self):
        self.write('Cargo.toml', '[package]\nname = "dev-env-smoke"\nversion = "0.1.0"\nedition = "2021"\n'
                   '[dependencies]\nitoa = "=1.0.15"\n')
        self.write('src/main.rs', 'fn main() { println!("{}", itoa::Buffer::new().format(42)); }\n')
        self.assertIn('42', self.cli('run', '--', 'cargo', 'run', '--quiet'))
        target, = (self.storage / 'cargo').glob('*/target')
        self.assertTrue((target / 'debug').is_dir())
        self.cli('clean', '--apply')
        self.assertFalse(target.exists())
        self.assertTrue((self.project / 'Cargo.lock').is_file())

    def test_composer(self):
        self.write('composer.json', '{"name":"devenv/smoke","require":{"psr/log":"3.0.2"}}')
        self.write('app.php', "<?php require __DIR__ . '/vendor/autoload.php'; "
                   "if (interface_exists('Psr\\Log\\LoggerInterface')) { echo 'ready'; }\n")
        self.assertIn('ready', self.cli('run', '--manager', 'composer', '--', 'php', 'app.php'))
        self.cli('clean', '--apply')
        self.assertTrue((self.project / 'vendor' / 'autoload.php').is_file())
        self.assertTrue((self.storage / 'cache' / 'composer').is_dir())

    def test_nuget(self):
        self.write('App.csproj', '<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup><OutputType>Exe</OutputType>'
                   '<TargetFramework>net8.0</TargetFramework></PropertyGroup><ItemGroup>'
                   '<PackageReference Include="Newtonsoft.Json" Version="13.0.3" />'
                   '</ItemGroup></Project>')
        self.write('Program.cs', 'System.Console.WriteLine(Newtonsoft.Json.JsonConvert.SerializeObject(42));')
        self.assertIn('42', self.cli('run', '--', 'dotnet', 'run', '--no-restore'))
        self.assertTrue((self.storage / 'cache' / 'nuget' / 'packages' / 'newtonsoft.json' / '13.0.3').is_dir())
        self.cli('clean', '--apply')
        self.assertTrue((self.project / 'App.csproj').is_file())

    def test_swiftpm(self):
        self.write('Package.swift', '// swift-tools-version: 5.9\nimport PackageDescription\n'
                   'let package = Package(name: "Probe", targets: [.executableTarget(name: "Probe")])\n')
        self.write('Sources/Probe/main.swift', 'print("ready")\n')
        self.assertIn('ready', self.cli('run', '--', 'swift', 'run'))
        scratch, = (self.storage / 'swiftpm').glob('*/scratch')
        self.cli('clean', '--apply')
        self.assertFalse(scratch.exists())
        self.assertTrue((self.project / 'Package.swift').is_file())


if __name__ == '__main__':
    unittest.main()
