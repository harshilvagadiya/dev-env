"""File ownership and subprocess helpers shared by Dev Env's installers."""

import os
from pathlib import Path
import shutil
import stat
import subprocess


WINDOWS = os.name == 'nt'


def path_exists(path):
    return os.path.lexists(path)


def is_link(path):
    if WINDOWS:
        return bool(path.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)
    return path.is_symlink()


def check_directory(base, path):
    """Check every descendant component without following links."""
    current = base
    for part in path.relative_to(base).parts:
        if part == '..':
            raise ValueError(f'Unexpected parent directory in {path}')
        current /= part
        if path_exists(current) and (is_link(current) or not current.is_dir()):
            raise ValueError(f'Expected a regular directory at {current}')
    return path


def remove_directory(base, path):
    checked = check_directory(base, path)
    if checked == base:
        raise ValueError(f'Refusing to remove the parent directory {base}')
    if checked.is_dir():
        if WINDOWS:
            text = str(checked)
            checked = '\\\\?\\UNC\\' + text[2:] if text.startswith('\\\\') else '\\\\?\\' + text
        shutil.rmtree(checked)


def run_command(command, cwd, env):
    name = command[0]
    if not Path(name).is_absolute() and ('/' in name or (WINDOWS and '\\' in name)):
        name = str(cwd / name)
    executable = shutil.which(name, path=env.get('PATH'))
    if not executable:
        raise ValueError(f'{command[0]} is required. Install it and open a new terminal.')
    subprocess.run([executable, *command[1:]], cwd=cwd, env=env, check=True)
