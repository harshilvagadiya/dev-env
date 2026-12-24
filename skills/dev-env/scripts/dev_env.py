"""Manage disposable development environments outside source repos."""

import argparse
from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

from dev_env_adapters import (ADAPTERS, APP_DIRS, MANAGERS, NODE_PASS_THROUGH, discover,
                              javascript_manager, supported_managers)
from dev_env_native import NativeInstall
from dev_env_platform import WINDOWS, check_directory, is_link, path_exists, remove_directory, run_command

if WINDOWS:
    import msvcrt
else:
    import fcntl


NODE_DEPENDENCIES = ('dependencies', 'devDependencies', 'optionalDependencies', 'peerDependencies')
BUCKETS = ('node', 'react', 'nextjs', 'fastify', 'fastify-react', 'fastify-nextjs')
VENV_BIN = 'Scripts' if WINDOWS else 'bin'
VENV_PYTHON = 'python.exe' if WINDOWS else 'python'


def default_root():
    if WINDOWS:
        return Path(os.environ.get('LOCALAPPDATA') or Path.home() / 'AppData' / 'Local') / 'DevEnv'
    if sys.platform == 'darwin':
        return Path.home() / 'Library' / 'Application Support' / 'DevEnv'
    data_home = Path(os.environ.get('XDG_DATA_HOME', ''))
    if not data_home.is_absolute():
        data_home = Path.home() / '.local' / 'share'
    return data_home / 'dev-env'


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def is_dependency_link(path):
    return os.path.isjunction(path) if WINDOWS else path.is_symlink()


def remove_dependency_link(path):
    if WINDOWS:
        path.rmdir()
    else:
        path.unlink()


def make_dependency_link(link, target):
    if not WINDOWS:
        link.symlink_to(target, target_is_directory=True)
        return
    env = {**os.environ, 'DEV_ENV_JUNCTION': str(link), 'DEV_ENV_TARGET': str(target)}
    run_command([
        'powershell.exe', '-NoProfile', '-NonInteractive', '-Command',
        'New-Item -ItemType Junction -Path $env:DEV_ENV_JUNCTION '
        '-Target $env:DEV_ENV_TARGET -ErrorAction Stop | Out-Null',
    ], link.parent, env)


def check_npm_filesystem(directory, destination):
    existing = next(path for path in (destination, *destination.parents) if path.is_dir())
    if directory.stat().st_dev != existing.stat().st_dev:
        raise ValueError('External npm installs need the project and storage on the same filesystem. '
                         'Use --root to select a folder on that filesystem.')


def move_dependency_directory(source, target):
    for attempt in range(7):
        try:
            source.rename(target)
            return
        except OSError as error:
            # Windows scanners can briefly hold files open when npm finishes installing.
            if not WINDOWS or getattr(error, 'winerror', None) not in (5, 32, 33) or attempt == 6:
                raise
            time.sleep(0.05 * 2 ** attempt)


def node_manifest(directory):
    manifest = directory / 'package.json'
    return read_json(manifest) if manifest.is_file() else None


def has_local_npm_dependencies(manifest):
    return any(spec.startswith(('file:', 'link:'))
               for key in NODE_DEPENDENCIES for spec in manifest.get(key, {}).values())


def declared_workspaces(project, manifest):
    workspaces = manifest.get('workspaces', [])
    if isinstance(workspaces, dict):
        workspaces = workspaces.get('packages', [])
    workspace_file = project / 'pnpm-workspace.yaml'
    if workspace_file.is_file():
        # The installer reads YAML. These conventional globs only help identify the stack.
        workspaces = [*workspaces, 'apps/*', 'packages/*', *APP_DIRS]
    return [
        directory for pattern in workspaces if not pattern.startswith('!')
        for directory in project.glob(pattern)
        if directory.is_dir() and directory.resolve() == directory
    ]


def detect_project(project, external_next):
    python = next((name for name in ('uv.lock', 'requirements.txt', 'pyproject.toml')
                   if (project / name).is_file()), None)
    native = discover(project, node_manifest)
    root_node = node_manifest(project)
    is_workspace = root_node is not None and (
        root_node.get('workspaces') or (project / 'pnpm-workspace.yaml').is_file()
    )
    if is_workspace:
        directories = [project]
    else:
        directories = [project / name for name in APP_DIRS]
        directories.extend(project.glob('apps/*'))
        if root_node is not None and (not (python or native) or any(root_node.get(key) for key in NODE_DEPENDENCIES)):
            directories.insert(0, project)

    nodes = []
    for directory in directories:
        if directory.resolve() != directory:
            continue
        manifest = node_manifest(directory)
        if manifest is None:
            continue
        manager, version = javascript_manager(directory, manifest)
        if manager in NODE_PASS_THROUGH:
            continue
        if manager not in ('npm', 'pnpm'):
            raise ValueError(f'{directory} declares {manager}. Run dev-env managers for the supported tools.')
        members = declared_workspaces(project, manifest) if is_workspace else []
        dependencies = {
            package for item in (manifest, *(node_manifest(member) or {} for member in members))
            for key in NODE_DEPENDENCIES for package in item.get(key, {})
        }
        local_layout = (is_workspace or ('next' in dependencies and not external_next)
                        or (not WINDOWS and manager == 'npm' and has_local_npm_dependencies(manifest)))
        nodes.append({
            'directory': directory.relative_to(project).as_posix(),
            'members': sorted({member.relative_to(project).as_posix() for member in members
                               if member != directory and node_manifest(member) is not None}),
            'manager': manager,
            'version': version,
            'next': 'next' in dependencies,
            'fastify': 'fastify' in dependencies,
            'react': 'react' in dependencies,
            'layout': 'local' if local_layout else manager,
        })
    frontend = 'nextjs' if any(node['next'] for node in nodes) else (
        'react' if any(node['react'] for node in nodes) else ''
    )
    bucket = '-'.join(part for part in ('fastify' if any(node['fastify'] for node in nodes) else '',
                                       frontend) if part) or 'node'
    if not (python or nodes or native):
        raise ValueError(f'No supported dependency manifest detected at {project}. See dev-env managers.')
    plan = {'project': str(project), 'python': python, 'bucket': bucket, 'nodes': nodes}
    if native:
        plan['native'] = native
    return plan


def project_key(project):
    name = re.sub(r'[^a-z0-9-]+', '-', project.name.lower()).strip('-')[:32] or 'project'
    digest = sha256(os.fsencode(os.path.normcase(project))).hexdigest()[:10]
    return f'{name}-{digest}'


def retain_install_state(plan, stored):
    if not stored:
        return
    status = ('fingerprint', 'legacy_started', 'native_ready', 'native_started')
    ignored = {*status, 'native'}
    if ({k: v for k, v in stored.items() if k not in ignored} != {k: v for k, v in plan.items() if k not in ignored}
            or any(entry not in plan.get('native', []) for entry in stored.get('native', []))):
        raise ValueError('Project layout changed. Clean the previous environment before recreating it.')
    for field in status:
        if field in stored:
            plan[field] = stored[field]
    if 'legacy_started' not in stored and 'native_started' not in stored:
        plan['legacy_started'] = bool(stored.get('nodes') or stored.get('python'))


def select_native(plan, relative, executable, manager, prefer_existing):
    candidates = [entry for entry in plan.get('native', []) if relative.is_relative_to(Path(entry['directory']))]
    if manager:
        candidates = [entry for entry in candidates if entry['manager'] == manager]
        if not candidates:
            raise ValueError(f'No {manager} manifest for {relative}. Use --at to select an application folder.')
    else:
        matching = [entry for entry in candidates if executable and ADAPTERS[entry['manager']].matches_command(executable)]
        if matching:
            candidates = matching
        elif prefer_existing:
            return None
    if not candidates:
        return None
    depth = max(len(Path(entry['directory']).parts) for entry in candidates)
    closest = [entry for entry in candidates if len(Path(entry['directory']).parts) == depth]
    if len(closest) != 1:
        choices = ', '.join(entry['manager'] for entry in closest)
        raise ValueError(f'More than one package manager found at {relative}: {choices}. Use --manager to choose one.')
    return closest[0]


class Environment:
    def __init__(self, root, project):
        if project.is_relative_to(root) or root.is_relative_to(project) or root == Path(root.anchor):
            raise ValueError('Choose a storage folder separate from the project directory.')
        self.root = root
        self.project = project
        self.key = project_key(project)
        self.registry = check_directory(root, root / '.projects')
        self.state_file = self.registry / f'{self.key}.json'
        self.python_home = check_directory(root, root / 'python' / self.key)
        self.venv = self.python_home / '.venv'

    @contextmanager
    def locked(self):
        self.registry.mkdir(parents=True, exist_ok=True)
        lock = self.registry / f'{self.key}.lock'
        if path_exists(lock) and is_link(lock):
            raise ValueError(f'Unexpected link at {lock}')
        with lock.open('a+b') as stream:
            stream.seek(0)
            try:
                if WINDOWS:
                    msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as exc:
                raise ValueError('This project is already running or being managed in another terminal.') from exc
            try:
                yield
            finally:
                stream.seek(0)
                if WINDOWS:
                    msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    fcntl.flock(stream.fileno(), fcntl.LOCK_UN)

    def stored_plan(self):
        if not path_exists(self.state_file):
            return None
        if is_link(self.state_file):
            raise ValueError(f'Unexpected link at {self.state_file}')
        plan = read_json(self.state_file)
        if Path(plan['project']) != self.project or plan['bucket'] not in BUCKETS:
            raise ValueError(f'Invalid project record at {self.state_file}')
        return plan

    def save(self, plan):
        temporary = self.state_file.with_suffix('.tmp')
        if path_exists(temporary) and is_link(temporary):
            raise ValueError(f'Unexpected link at {temporary}')
        temporary.write_text(json.dumps(plan, indent=2) + '\n', encoding='utf-8')
        temporary.replace(self.state_file)

    def node_home(self, plan, node):
        bucket = self.root / plan['bucket'] / self.key
        relative = Path(node['directory'])
        self.node_directory(node['directory'])
        return check_directory(self.root, bucket / relative)

    def node_directory(self, relative):
        path = Path(relative)
        if path.is_absolute() or path.drive or '..' in path.parts:
            raise ValueError(f'Invalid project subdirectory {relative}')
        return check_directory(self.project, self.project / path)

    def native_install(self, entry):
        self.node_directory(entry['directory'])
        if entry['manager'] not in ADAPTERS:
            raise ValueError(f"Unknown native package manager {entry['manager']}")
        return NativeInstall(self.root, self.project, self.key, entry)

    def native_env(self):
        return self.environment({'python': None})

    def environment(self, plan, node=None):
        env = os.environ.copy()
        cache = check_directory(self.root, self.root / 'cache')
        env.update({
            'UV_CACHE_DIR': str(check_directory(cache, cache / 'uv')),
            'UV_PYTHON_INSTALL_DIR': str(check_directory(cache, cache / 'uv-python')),
            'npm_config_cache': str(check_directory(cache, cache / 'npm')),
            'PNPM_CONFIG_STORE_DIR': str(check_directory(cache, cache / 'pnpm')),
        })
        if plan['python']:
            check_directory(self.root, self.venv)
            env.pop('PYTHONHOME', None)
            env.update(VIRTUAL_ENV=str(self.venv), UV_PROJECT_ENVIRONMENT=str(self.venv))
            env['PATH'] = str(self.venv / VENV_BIN) + os.pathsep + env.get('PATH', '')
        env.pop('DEV_ENV_NODE_DEPENDENCIES', None)
        if node and node['layout'] != 'local':
            folder = 'node_modules' if node['layout'] == 'npm' else 'virtual-store'
            env['DEV_ENV_NODE_DEPENDENCIES'] = str(self.node_home(plan, node) / folder)
        if node and node['manager'] == 'pnpm':
            store = (str(self.node_home(plan, node) / 'virtual-store')
                     if node['layout'] == 'pnpm' else 'node_modules/.pnpm')
            env.update(PNPM_CONFIG_VIRTUAL_STORE_DIR=store, PNPM_CONFIG_VIRTUAL_STORE_TYPE='project')
            if re.match(r'^[1-9]\.', node['version']) or node['version'].startswith('10.'):
                env.update(npm_config_store_dir=str(cache / 'pnpm'),
                           npm_config_virtual_store_dir=store, npm_config_enable_global_virtual_store='false')
        return env

    def python_sync(self, plan):
        if not plan['python']:
            return
        env = self.environment(plan)
        if plan['python'] == 'uv.lock':
            run_command(['uv', 'sync', '--locked'], self.project, env)
            return
        interpreter = self.venv / VENV_BIN / VENV_PYTHON
        if not interpreter.is_file():
            run_command(['uv', 'venv', '--seed', str(self.venv)], self.project, env)
        run_command(['uv', 'pip', 'install', '--python', str(interpreter), '-r', plan['python']],
                    self.project, env)

    def pnpm_command(self, node):
        if not node['version'] and shutil.which('pnpm'):
            return ['pnpm']
        version = node['version'] or '12'
        if not re.fullmatch(r'\d+(?:\.\d+){0,2}(?:-[0-9A-Za-z.-]+)?', version):
            raise ValueError(f'Unsupported pnpm version pin {version!r}')
        return ['npm', 'exec', '--yes', f'--package=pnpm@{version}', '--', 'pnpm']

    def add_python(self, plan, packages, env):
        if plan['python'] == 'uv.lock':
            run_command(['uv', 'add', *packages], self.project, env)
            return
        if plan['python'] != 'requirements.txt':
            raise ValueError('Add dependencies in pyproject.toml and run dev-env sync.')
        if any(package.startswith(('-', '#')) or '\r' in package or '\n' in package for package in packages):
            raise ValueError('Provide Python requirement strings such as requests==2.34.0.')
        manifest = self.project / 'requirements.txt'
        original = manifest.read_bytes()
        lines = set(original.splitlines())
        name_pattern = rb'^\s*([A-Za-z0-9][A-Za-z0-9._-]*)(?=\s|\[|[<>=!~;@]|$)'
        existing_names = {
            re.sub(rb'[-_.]+', b'-', match.group(1).lower())
            for line in lines if (match := re.match(name_pattern, line))
        }
        newline = b'\r\n' if b'\r\n' in original else b'\n'
        additions = [package.encode('utf-8') for package in dict.fromkeys(packages)
                     if package.encode('utf-8') not in lines]
        for requirement in additions:
            match = re.match(name_pattern, requirement)
            if not match:
                raise ValueError('Pass a named Python requirement, such as requests>=2.')
            name = re.sub(rb'[-_.]+', b'-', match.group(1).lower())
            if name in existing_names:
                raise ValueError(f'{name.decode()} is already declared. Edit requirements.txt and run dev-env sync.')
            existing_names.add(name)
        run_command(['uv', 'pip', 'install', *packages], self.project, env)
        if additions:
            with manifest.open('ab') as stream:
                if original and not original.endswith((b'\r', b'\n')):
                    stream.write(newline)
                stream.write(newline.join(additions) + newline)

    def modules_paths(self, node):
        return [self.node_directory(name) / 'node_modules'
                for name in (node['directory'], *node['members'])]

    def check_modules(self, plan, node):
        paths = self.modules_paths(node)
        home = self.node_home(plan, node)
        target = check_directory(self.root, home / 'node_modules')
        pending = home / '.installing'
        if path_exists(pending) and (is_link(pending) or not pending.is_file()):
            raise ValueError(f'Unexpected install marker at {pending}')
        for modules in paths:
            if not path_exists(modules):
                continue
            if is_link(modules):
                if node['layout'] == 'npm' and is_dependency_link(modules) and modules.resolve() == target:
                    continue
            elif modules.is_dir():
                owner = modules / '.dev-env-owner'
                if owner.is_file() and not is_link(owner) and owner.read_bytes() == self.key.encode('ascii'):
                    continue
                if pending.is_file():
                    continue
            raise ValueError(f'Unmanaged dependency folder at {modules}. Move it aside before managing this project.')
        return paths, home, target, pending

    def node_install(self, plan, node, packages=(), package_directory=None):
        paths, home, target, pending = self.check_modules(plan, node)
        modules = paths[0]
        cwd = modules.parent
        if node['layout'] == 'npm':
            check_npm_filesystem(cwd, home)
        home.mkdir(parents=True, exist_ok=True)
        pending.touch()
        env = self.environment(plan, node)
        member = package_directory.relative_to(cwd).as_posix() if package_directory and package_directory != cwd else ''
        if node['manager'] == 'pnpm':
            args = ['add', *packages] if packages else ['install']
            if not packages and (cwd / 'pnpm-lock.yaml').is_file():
                args.append('--frozen-lockfile')
            selector = ['--filter', f'./{member}'] if member else []
            command = [*self.pnpm_command(node), *selector, *args]
        else:
            locked = any((cwd / name).is_file() for name in ('package-lock.json', 'npm-shrinkwrap.json'))
            selector = [f'--workspace=./{member}'] if member else []
            command = ['npm', 'install' if packages or not locked else 'ci', '--no-audit', '--no-fund',
                       *selector, *packages]

        if node['layout'] == 'npm':
            if is_dependency_link(modules):
                remove_dependency_link(modules)
            if target.is_dir():
                if modules.exists():
                    raise ValueError(f'Both dependency folders exist. Inspect {modules} and {target}.')
                move_dependency_directory(target, modules)
        try:
            run_command(command, cwd, env)
        finally:
            for path in paths:
                if path.is_dir() and not is_link(path):
                    owner = path / '.dev-env-owner'
                    if path_exists(owner) and (is_link(owner) or not owner.is_file()):
                        raise ValueError(f'Unexpected ownership marker at {owner}')
                    owner.write_text(self.key, encoding='ascii')
            if node['layout'] == 'npm' and modules.is_dir() and not is_link(modules):
                if not WINDOWS and has_local_npm_dependencies(node_manifest(cwd) or {}):
                    # npm's relative links to local packages must stay relative to the project.
                    node['layout'] = 'local'
                    self.save(plan)
                else:
                    move_dependency_directory(modules, target)
                    make_dependency_link(modules, target)
            pending.unlink()

    def digest_files(self, paths):
        digest = sha256()
        for path in sorted(paths, key=lambda file: file.relative_to(self.project).as_posix()):
            if path.is_file():
                name = path.relative_to(self.project).as_posix()
                digest.update(name.encode('utf-8') + b'\0' + sha256(path.read_bytes()).digest())
        return digest.hexdigest()

    def fingerprint(self, plan):
        inputs = {'requirements.txt', 'pyproject.toml', 'uv.lock', '.python-version'} if plan['python'] else set()
        for node in plan['nodes']:
            for directory in (node['directory'], *node['members']):
                inputs.update((Path(directory) / name).as_posix() for name in (
                    'package.json', 'package-lock.json', 'npm-shrinkwrap.json', 'pnpm-lock.yaml',
                    'pnpm-workspace.yaml', '.npmrc', '.node-version', '.nvmrc',
                ))
        return self.digest_files(self.project / name for name in inputs)

    def sync_native(self, plan, entry, force=False, packages=()):
        install = self.native_install(entry)
        marker = f"{entry['manager']}:{entry['directory']}"
        ready = plan.setdefault('native_ready', {})
        if not (force or packages) and ready.get(marker) == self.digest_files(install.tracked_files()) and install.ready():
            return
        install.owned_paths()
        started = plan.setdefault('native_started', [])
        if marker not in started:
            started.append(marker)
        ready.pop(marker, None)
        self.save(plan)
        install.describe()
        install.install(self.native_env(), packages)
        ready[marker] = self.digest_files(install.tracked_files())
        self.save(plan)

    def is_ready(self, plan):
        if plan.get('fingerprint') != self.fingerprint(plan):
            return False
        if plan['python'] and not (self.venv / VENV_BIN / VENV_PYTHON).is_file():
            return False
        for node in plan['nodes']:
            paths, home, target, pending = self.check_modules(plan, node)
            if pending.exists():
                return False
            has_dependencies = any((node_manifest(path.parent) or {}).get(key)
                                   for path in paths for key in NODE_DEPENDENCIES)
            if not has_dependencies:
                continue
            if node['layout'] == 'npm' and not target.is_dir():
                return False
            if node['layout'] == 'pnpm' and not (home / 'virtual-store').is_dir():
                return False
            if not paths[0].is_dir():
                return False
        return True

    def sync(self, plan):
        for node in plan['nodes']:
            paths, home, _, _ = self.check_modules(plan, node)
            if node['layout'] == 'npm':
                check_npm_filesystem(paths[0].parent, home)
        plan.pop('fingerprint', None)
        plan['legacy_started'] = True
        self.save(plan)
        self.python_sync(plan)
        for node in plan['nodes']:
            self.node_install(plan, node)
        plan['fingerprint'] = self.fingerprint(plan)
        self.save(plan)

    def clean(self, plan, apply):
        legacy_started = plan.get('legacy_started', 'native_started' not in plan)
        nodes = [self.check_modules(plan, node)[0] for node in plan['nodes']] if legacy_started else []
        started = set(plan.get('native_started', []))
        installs = [self.native_install(entry) for entry in plan.get('native', [])
                    if f"{entry['manager']}:{entry['directory']}" in started]
        for install in installs:
            install.owned_paths()
        folders = []
        if legacy_started and plan['python']:
            folders.append(self.python_home)
        if legacy_started and plan['nodes']:
            folders.append(check_directory(self.root, self.root / plan['bucket'] / self.key))
        for paths in nodes:
            for path in paths:
                if not path_exists(path):
                    continue
                print(f'Remove {path}', flush=True)
                if apply:
                    if is_dependency_link(path):
                        remove_dependency_link(path)
                    else:
                        remove_directory(self.project, path)
        for folder in folders:
            if folder.exists():
                print(f'Remove {folder}', flush=True)
                if apply:
                    remove_directory(self.root, folder)
        for install in installs:
            install.clean(apply)
        if apply:
            self.state_file.unlink()

    def describe(self, plan, *, include_native=True):
        print(f"Project: {self.project}", flush=True)
        if plan['python']:
            print(f"  Python ({plan['python']}): {self.venv}", flush=True)
        for node in plan['nodes']:
            home = self.node_home(plan, node)
            destination = {
                'npm': home / 'node_modules',
                'pnpm': home / 'virtual-store',
                'local': self.node_directory(node['directory']) / 'node_modules',
            }[node['layout']]
            print(f"  {plan['bucket']} ({node['manager']}, {node['directory']}): {destination}", flush=True)
        if include_native:
            for entry in plan.get('native', []):
                self.native_install(entry).describe()


def main(argv):
    if sys.version_info < (3, 12):
        raise ValueError('Python 3.12 or newer is required.')
    args_only, separator, trailing = argv, '', []
    if '--' in argv:
        split = argv.index('--')
        args_only, separator, trailing = argv[:split], '--', argv[split + 1:]
    parser = argparse.ArgumentParser(prog='dev-env', description=__doc__)
    parser.add_argument('--root', type=Path, default=Path(os.environ.get('DEV_ENV_ROOT') or default_root()))
    subcommands = parser.add_subparsers(dest='command', required=True)
    subcommands.add_parser('list', help='Show managed projects')
    inventory = subcommands.add_parser('managers', help='Show supported package managers and storage modes')
    inventory.add_argument('--json', action='store_true', help='Print capabilities as JSON')
    for name in ('plan', 'sync', 'run', 'add', 'clean'):
        subcommand = subcommands.add_parser(name)
        subcommand.add_argument('project', type=Path, nargs='?', default=Path.cwd())
        if name in ('plan', 'sync'):
            subcommand.add_argument('--external-next', action='store_true',
                                    help='Use external dependencies for Next.js when its resolver is configured')
        if name in ('run', 'add'):
            subcommand.add_argument('--at', default='.', help='Directory inside the project (e.g. frontend)')
        if name in ('sync', 'run', 'add'):
            subcommand.add_argument('--manager', choices=sorted(ADAPTERS), help='Select a native package-manager adapter')
        if name == 'add':
            subcommand.add_argument('--python', action='store_true', help='Use Python in a mixed-language project')
        if name == 'clean':
            subcommand.add_argument('--apply', action='store_true', help='Remove the listed dependencies')
    args = parser.parse_args(args_only)
    if (args.command in ('run', 'add')) != bool(separator and trailing):
        parser.error('Use -- followed by a command for run or a package for add.')
    if args.command == 'managers':
        capabilities = supported_managers()
        if args.json:
            print(json.dumps(capabilities, indent=2))
        else:
            for capability in capabilities:
                add = 'yes' if capability['add'] else 'manifest'
                print(f"{capability['id']:<10} {capability['ecosystem']:<12} {capability['storage']:<12} add: {add}")
        return
    root = args.root.expanduser().resolve()
    if args.command == 'list':
        for record in sorted(check_directory(root, root / '.projects').glob('*.json')):
            if not is_link(record):
                plan = read_json(record)
                Environment(root, Path(plan['project'])).describe(plan)
        return
    project = args.project.expanduser().resolve()
    project_env = Environment(root, project)
    if args.command == 'plan':
        stored = project_env.stored_plan()
        external = args.external_next or bool(stored and any(
            node['next'] and node['layout'] != 'local' for node in stored['nodes']
        ))
        project_env.describe(detect_project(project, external))
        return
    with project_env.locked():
        stored = project_env.stored_plan()
        if args.command == 'clean':
            if stored is None:
                raise ValueError(f'No managed environment for {project}')
            project_env.clean(stored, args.apply)
            if not args.apply:
                print('Add --apply to remove these generated dependencies.')
            return
        external = getattr(args, 'external_next', False) or bool(stored and any(
            node['next'] and node['layout'] != 'local' for node in stored['nodes']
        ))
        plan = detect_project(project, external)
        retain_install_state(plan, stored)
        if args.command == 'sync':
            if not args.manager and (plan['nodes'] or plan['python']):
                project_env.describe(plan, include_native=False)
                project_env.sync(plan)
            entries = [entry for entry in plan.get('native', []) if not args.manager or entry['manager'] == args.manager]
            if args.manager and not entries:
                raise ValueError(f'No {args.manager} project detected at {project}.')
            for entry in entries:
                project_env.sync_native(plan, entry, force=True)
            return
        cwd = project_env.node_directory(args.at)
        relative = cwd.relative_to(project)
        node = next((item for item in plan['nodes']
                     if relative.as_posix() in (item['directory'], *item['members'])), None)
        executable = trailing[0] if args.command == 'run' else None
        explicit_python = args.command == 'add' and args.python
        if explicit_python and args.manager:
            raise ValueError('Choose either --python or --manager for add.')
        python_command = executable and Path(executable).stem.lower() in ('python', 'python3', 'uv')
        prefer_existing = bool(node or (plan['python'] and (cwd == project or python_command)))
        native = None if explicit_python else select_native(plan, relative, executable, args.manager, prefer_existing)
        if native:
            if args.command == 'add':
                project_env.sync_native(plan, native, packages=trailing)
            else:
                project_env.sync_native(plan, native)
                project_env.native_install(native).run(trailing, cwd, project_env.native_env())
            return
        if not (plan['nodes'] or plan['python']):
            raise ValueError('Use --at to select the folder containing a supported project manifest.')
        if not project_env.is_ready(plan):
            project_env.describe(plan, include_native=False)
            project_env.sync(plan)
        env = project_env.environment(plan, node)
        if args.command == 'add':
            if args.python and not plan['python']:
                raise ValueError(f'No managed Python project at {project}.')
            project_env.save(plan)
            if node and not args.python:
                project_env.node_install(plan, node, trailing, cwd)
            elif plan['python']:
                project_env.add_python(plan, trailing, env)
            else:
                raise ValueError(f'No package manifest at {cwd}. Use --at with the application folder.')
            plan['fingerprint'] = project_env.fingerprint(plan)
            project_env.save(plan)
        else:
            package_manager = trailing[0].lower().removesuffix('.cmd')
            command = [*project_env.pnpm_command(node), *trailing[1:]] if (
                node and node['manager'] == 'pnpm' and package_manager == 'pnpm'
            ) else trailing
            if node and package_manager in ('npm', 'pnpm') and trailing[1:2] in (
                ['ci'], ['install'], ['i'], ['add'], ['uninstall'], ['remove'], ['update'],
            ):
                raise ValueError('Use dev-env sync or dev-env add for dependency installation.')
            if node and package_manager not in ('npm', 'pnpm', 'uv', 'python', 'node'):
                env['PATH'] = str(cwd / 'node_modules' / '.bin') + os.pathsep + env.get('PATH', '')
            run_command(command, cwd, env)


if __name__ == '__main__':
    try:
        main(sys.argv[1:])
    except subprocess.CalledProcessError as error:
        raise SystemExit(error.returncode) from None
    except KeyboardInterrupt:
        raise SystemExit(130) from None
    except (OSError, ValueError) as error:
        print(f'dev-env: {error}', file=sys.stderr)
        raise SystemExit(1) from None
