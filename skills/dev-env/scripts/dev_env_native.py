"""Run native adapters and track only directories owned by Dev Env."""

import json
import os
from pathlib import Path

from dev_env_adapters import ADAPTERS, install_args, native_command
from dev_env_platform import check_directory, is_link, path_exists, remove_directory, run_command


class NativeInstall:
    def __init__(self, root, project, key, entry):
        self.root = root
        self.adapter = ADAPTERS[entry['manager']]
        self.relative = Path(entry['directory'])
        self.directory = check_directory(project, project / self.relative)
        self.home = check_directory(root, root / self.adapter.name / key / self.relative)
        self.owner = self.home / '.dev-env-owner'
        self.owner_id = f'{key}:{self.adapter.name}:{self.relative.as_posix()}'.encode('utf-8')

    def tracked_files(self):
        return {path for pattern in self.adapter.inputs for path in self.directory.glob(pattern) if path.is_file()}

    def location(self, binding):
        parent = self.root / 'cache' if binding.shared else self.home
        return check_directory(self.root, parent / binding.folder)

    def owned_paths(self):
        paths = [self.location(binding) for binding in self.adapter.locations if not binding.shared]
        if path_exists(self.owner):
            if is_link(self.owner) or not self.owner.is_file() or self.owner.read_bytes() != self.owner_id:
                raise ValueError(f'Unexpected ownership marker at {self.owner}')
        elif any(path_exists(path) for path in paths):
            raise ValueError(f'Unmanaged install at {self.home}. Choose a different storage root.')
        return [path for path in paths if path.is_dir()]

    def configure(self, env, prepare=False):
        self.owned_paths()
        if prepare and any(not binding.shared for binding in self.adapter.locations):
            self.home.mkdir(parents=True, exist_ok=True)
            if not path_exists(self.owner):
                with self.owner.open('xb') as marker:
                    marker.write(self.owner_id)
        env = env.copy()
        options = []
        for binding in self.adapter.locations:
            location = self.location(binding)
            if prepare:
                location.mkdir(parents=True, exist_ok=True)
            if binding.setting.startswith('-'):
                if binding.setting.endswith('='):
                    options.append(binding.setting + str(location))
                else:
                    options.extend((binding.setting, str(location)))
            else:
                env[binding.setting] = str(location)
        return env, options

    def ready(self):
        paths = self.owned_paths()
        if self.adapter.install_folder:
            return self.home / self.adapter.install_folder in paths
        if self.adapter.name == 'composer':
            manifest = json.loads((self.directory / 'composer.json').read_text(encoding='utf-8-sig'))
            configured = os.environ.get('COMPOSER_VENDOR_DIR') or manifest.get('config', {}).get('vendor-dir', 'vendor')
            return (self.directory / configured / 'autoload.php').is_file()
        if self.adapter.name in ('yarn', 'bun'):
            manifest = json.loads((self.directory / 'package.json').read_text(encoding='utf-8-sig'))
            if not any(manifest.get(key) for key in ('dependencies', 'devDependencies', 'optionalDependencies',
                                                     'peerDependencies', 'workspaces')):
                return True
        return not self.adapter.readiness_files or any(
            (self.directory / file).exists() for file in self.adapter.readiness_files
        )

    def install(self, env, packages=()):
        if packages and not self.adapter.add:
            raise ValueError(f'{self.adapter.name} adds dependencies through its project manifest. Edit it and run dev-env sync.')
        env, options = self.configure(env, prepare=True)
        if self.adapter.name == 'bundler' and not packages and any(
            (self.directory / name).is_file() for name in ('Gemfile.lock', 'gems.locked')
        ):
            env['BUNDLE_FROZEN'] = 'true'
        command = (*self.adapter.add, *packages) if packages else install_args(self.adapter, self.directory)
        run_command(native_command(self.adapter, command, self.directory, options, prefer_wrapper=True), self.directory, env)

    def run(self, command, cwd, env):
        env, options = self.configure(env, prepare=True)
        run_command(native_command(self.adapter, command, self.directory, options), cwd, env)

    def clean(self, apply):
        for directory in self.owned_paths():
            print(f'Remove {directory}', flush=True)
            if apply:
                remove_directory(self.root, directory)
        if apply and path_exists(self.owner):
            self.owner.unlink()

    def describe(self):
        label = f'{self.adapter.ecosystem} ({self.adapter.name}, {self.relative.as_posix()})'
        owned = [str(self.location(binding)) for binding in self.adapter.locations if not binding.shared]
        shared = [str(self.location(binding)) for binding in self.adapter.locations if binding.shared]
        for path in owned:
            print(f'  {label}, managed: {path}', flush=True)
        for path in shared:
            print(f'  {label}, shared cache: {path}', flush=True)
        if not owned:
            print(f'  {label}, install layout: package manager defaults', flush=True)
