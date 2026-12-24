"""Native package-manager capabilities, discovery and command construction."""

from dataclasses import dataclass
import json
import os
from pathlib import Path
import re

from dev_env_platform import WINDOWS, is_link


NODE_PASS_THROUGH = ('yarn', 'bun', 'deno')
APP_DIRS = ('api', 'backend', 'client', 'frontend', 'server', 'web')


@dataclass(frozen=True)
class Location:
    setting: str
    folder: str
    shared: bool = True


@dataclass(frozen=True)
class Adapter:
    name: str
    ecosystem: str
    sync: tuple[str, ...]
    inputs: tuple[str, ...]
    locations: tuple[Location, ...] = ()
    add: tuple[str, ...] = ()
    wrapper: str = ''
    install_folder: str = ''
    readiness_files: tuple[str, ...] = ()

    @property
    def executable(self):
        return self.sync[0]

    def matches_command(self, command):
        executable = Path(command).name.lower().removesuffix('.exe').removesuffix('.cmd').removesuffix('.bat')
        return executable == self.executable or executable == self.wrapper


ADAPTERS = {adapter.name: adapter for adapter in (
    Adapter('yarn', 'JavaScript', ('yarn', 'install'), ('package.json', 'yarn.lock', '.yarnrc', '.yarnrc.yml'),
            (Location('YARN_CACHE_FOLDER', 'yarn/packages'), Location('YARN_GLOBAL_FOLDER', 'yarn/global')),
            ('yarn', 'add'), readiness_files=('node_modules', '.pnp.cjs', '.pnp.js')),
    Adapter('bun', 'JavaScript', ('bun', 'install'), ('package.json', 'bun.lock', 'bun.lockb', 'bunfig.toml'),
            (Location('BUN_INSTALL_CACHE_DIR', 'bun'),), ('bun', 'add'), readiness_files=('node_modules',)),
    Adapter('deno', 'JavaScript', ('deno', 'install'), ('deno.json', 'deno.jsonc', 'deno.lock', 'package.json'),
            (Location('DENO_DIR', 'deno'),), ('deno', 'add')),
    Adapter('cargo', 'Rust', ('cargo', 'fetch'), ('Cargo.toml', 'Cargo.lock', '.cargo/config', '.cargo/config.toml'),
            (Location('CARGO_HOME', 'cargo'), Location('CARGO_TARGET_DIR', 'target', False)), ('cargo', 'add')),
    Adapter('go', 'Go', ('go', 'mod', 'download', 'all'), ('go.mod', 'go.sum', 'go.work', 'go.work.sum'),
            (Location('GOMODCACHE', 'go/modules'), Location('GOCACHE', 'build', False)), ('go', 'get')),
    Adapter('composer', 'PHP', ('composer', 'install', '--no-interaction'), ('composer.json', 'composer.lock'),
            (Location('COMPOSER_CACHE_DIR', 'composer'),), ('composer', 'require', '--no-interaction')),
    Adapter('bundler', 'Ruby', ('bundle', 'install'), ('Gemfile', 'Gemfile.lock', 'gems.rb', 'gems.locked', '.bundle/config'),
            (Location('BUNDLE_USER_CACHE', 'bundler'), Location('BUNDLE_PATH', 'gems', False)), ('bundle', 'add'),
            install_folder='gems'),
    Adapter('nuget', '.NET', ('dotnet', 'restore'),
            ('*.sln', '*.slnx', '*.csproj', '*.fsproj', '*.vbproj', 'packages.lock.json', 'NuGet.Config',
             'nuget.config', 'Directory.Packages.props', 'Directory.Build.props', 'Directory.Build.targets', 'global.json'),
            (Location('NUGET_PACKAGES', 'nuget/packages'), Location('NUGET_HTTP_CACHE_PATH', 'nuget/http')),
            ('dotnet', 'add', 'package')),
    Adapter('maven', 'JVM', ('mvn', '--batch-mode', 'dependency:go-offline'),
            ('pom.xml', '.mvn/maven.config', '.mvn/jvm.config', '.mvn/wrapper/maven-wrapper.properties'),
            (Location('-Dmaven.repo.local=', 'maven'),), wrapper='mvnw'),
    Adapter('gradle', 'JVM', ('gradle', 'dependencies'),
            ('settings.gradle', 'settings.gradle.kts', 'build.gradle', 'build.gradle.kts', 'gradle.properties',
             'gradle.lockfile', 'gradle/libs.versions.toml', 'gradle/wrapper/gradle-wrapper.properties'),
            (Location('GRADLE_USER_HOME', 'gradle'), Location('--project-cache-dir', 'project-cache', False)),
            wrapper='gradlew'),
    Adapter('swiftpm', 'Swift', ('swift', 'package', 'resolve'), ('Package.swift', 'Package.resolved'),
            (Location('--cache-path', 'swiftpm'), Location('--scratch-path', 'scratch', False))),
    Adapter('dart', 'Dart', ('dart', 'pub', 'get'), ('pubspec.yaml', 'pubspec.lock', 'pubspec_overrides.yaml'),
            (Location('PUB_CACHE', 'pub'),), ('dart', 'pub', 'add'), readiness_files=('.dart_tool/package_config.json',)),
    Adapter('flutter', 'Flutter', ('flutter', 'pub', 'get'), ('pubspec.yaml', 'pubspec.lock', 'pubspec_overrides.yaml'),
            (Location('PUB_CACHE', 'pub'),), ('flutter', 'pub', 'add'), readiness_files=('.dart_tool/package_config.json',)),
    Adapter('mix', 'Elixir', ('mix', 'deps.get'), ('mix.exs', 'mix.lock'),
            (Location('MIX_DEPS_PATH', 'deps', False), Location('MIX_BUILD_ROOT', 'build', False))),
    Adapter('conan', 'C/C++', ('conan', 'install', '.', '--build=missing'), ('conanfile.py', 'conanfile.txt', 'conan.lock'),
            (Location('--output-folder', 'output', False),)),
    Adapter('vcpkg', 'C/C++', ('vcpkg', 'install'), ('vcpkg.json', 'vcpkg-configuration.json'),
            (Location('VCPKG_DEFAULT_BINARY_CACHE', 'vcpkg/binaries'), Location('VCPKG_DOWNLOADS', 'vcpkg/downloads'))),
)}

LEGACY_MANAGERS = {'uv': 'Python', 'npm': 'JavaScript', 'pnpm': 'JavaScript'}
MANAGERS = tuple(sorted(ADAPTERS.keys() | LEGACY_MANAGERS.keys()))


def supported_managers():
    return [
        {'id': name, 'ecosystem': ecosystem, 'storage': 'managed', 'add': True}
        for name, ecosystem in LEGACY_MANAGERS.items()
    ] + [
        {'id': adapter.name, 'ecosystem': adapter.ecosystem, 'add': bool(adapter.add),
         'storage': 'managed' if any(not location.shared for location in adapter.locations) else 'shared-cache'}
        for adapter in ADAPTERS.values()
    ]


def javascript_manager(directory, manifest):
    manager, _, version = (manifest or {}).get('packageManager', '').partition('@')
    if manager:
        return manager, version.split('+', 1)[0]
    signals = (
        ('deno', ('deno.json', 'deno.jsonc')),
        ('pnpm', ('pnpm-lock.yaml', 'pnpm-workspace.yaml')),
        ('yarn', ('yarn.lock',)),
        ('bun', ('bun.lock', 'bun.lockb')),
    )
    for name, files in signals:
        if any((directory / file).is_file() for file in files):
            return name, ''
    return 'npm', ''


def project_directories(project):
    candidates = [project, *(project / name for name in APP_DIRS),
                  *(child for directory in ('apps', 'packages', 'services', 'src')
                    for child in sorted(project.glob(f'{directory}/*')))]
    return [directory for directory in dict.fromkeys(candidates) if directory.is_dir() and not is_link(directory)
            and directory.resolve() == directory]


def discover(project, manifests):
    """Discover supported manifests in the root and conventional app folders."""
    entries = []
    for directory in project_directories(project):
        def has(*names):
            return any((directory / name).is_file() for name in names)

        manifest = manifests(directory)
        manager, _ = javascript_manager(directory, manifest)
        choices = []
        if manager in NODE_PASS_THROUGH and (manifest is not None or manager == 'deno'):
            root_manifest = manifests(project) if directory != project else None
            workspace = (root_manifest or {}).get('workspaces')
            if not workspace or javascript_manager(project, root_manifest)[0] != manager:
                choices.append(manager)
        if has('Cargo.toml'):
            root_is_workspace = (directory != project and (project / 'Cargo.toml').is_file()
                                 and re.search(r'^\s*\[workspace\]', read_text(project / 'Cargo.toml'), re.M))
            if not root_is_workspace:
                choices.append('cargo')
        if has('go.mod', 'go.work') and (directory == project or not (project / 'go.work').is_file()):
            choices.append('go')
        for tool, names in (
            ('composer', ('composer.json',)), ('bundler', ('Gemfile', 'gems.rb')),
            ('swiftpm', ('Package.swift',)), ('mix', ('mix.exs',)),
            ('conan', ('conanfile.py', 'conanfile.txt')), ('vcpkg', ('vcpkg.json',)),
        ):
            if has(*names):
                choices.append(tool)
        if has('settings.gradle', 'settings.gradle.kts', 'build.gradle', 'build.gradle.kts'):
            if directory == project or not any((project / file).is_file() for file in ('settings.gradle', 'settings.gradle.kts')):
                choices.append('gradle')
        if has('pom.xml') and (directory == project or not (project / 'pom.xml').is_file()):
            choices.append('maven')
        dotnet_inputs = ADAPTERS['nuget'].inputs
        if any(path.is_file() for pattern in dotnet_inputs[:5] for path in directory.glob(pattern)):
            root_solution = any(path.is_file() for pattern in dotnet_inputs[:2] for path in project.glob(pattern))
            if directory == project or not root_solution:
                choices.append('nuget')
        if has('pubspec.yaml'):
            flutter = re.search(r'^\s*sdk:\s*[\'"]?flutter[\'"]?\s*(?:#.*)?$', read_text(directory / 'pubspec.yaml'), re.M)
            choices.append('flutter' if flutter else 'dart')
        entries.extend({'manager': name, 'directory': directory.relative_to(project).as_posix()} for name in choices)
    return entries


def read_text(path):
    return path.read_text(encoding='utf-8-sig')


def install_args(adapter, directory):
    command = adapter.sync
    if adapter.name == 'yarn' and (directory / 'yarn.lock').is_file():
        manifest = json.loads(read_text(directory / 'package.json'))
        _, version = javascript_manager(directory, manifest)
        classic = version.startswith('1.') if version else '# yarn lockfile v1' in read_text(directory / 'yarn.lock')[:256]
        return (*command, '--frozen-lockfile' if classic else '--immutable')
    if adapter.name == 'bun' and any((directory / name).is_file() for name in ('bun.lock', 'bun.lockb')):
        return (*command, '--frozen-lockfile')
    if adapter.name == 'deno' and (directory / 'deno.lock').is_file():
        return (*command, '--frozen')
    if adapter.name == 'cargo' and (directory / 'Cargo.lock').is_file():
        return (*command, '--locked')
    if adapter.name == 'nuget' and (directory / 'packages.lock.json').is_file():
        return (*command, '--locked-mode')
    return command


def native_command(adapter, command, directory, options, prefer_wrapper=False):
    executable, *arguments = command
    if not adapter.matches_command(executable):
        return list(command)
    suffix = '' if not WINDOWS else ('.cmd' if adapter.name == 'maven' else '.bat')
    wrapper_name = adapter.wrapper + suffix
    wrapper = directory / wrapper_name
    if adapter.wrapper and wrapper.is_file() and (prefer_wrapper or Path(executable).stem == adapter.wrapper):
        prefix = ['sh', str(wrapper)] if not WINDOWS and not os.access(wrapper, os.X_OK) else [str(wrapper)]
    else:
        prefix = [executable]
    subcommands = {'swiftpm': ('package', 'build', 'run', 'test'), 'conan': ('install', 'build')}
    if adapter.name in subcommands:
        if arguments and arguments[0] in subcommands[adapter.name]:
            return [*prefix, arguments[0], *options, *arguments[1:]]
        return [*prefix, *arguments]
    return [*prefix, *options, *arguments]
