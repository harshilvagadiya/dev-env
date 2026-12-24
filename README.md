# Dev Env

[![Smoke tests](https://github.com/harshilvagadiya/dev-env/actions/workflows/smoke.yml/badge.svg)](https://github.com/harshilvagadiya/dev-env/actions/workflows/smoke.yml)
[![Latest release](https://img.shields.io/github/v/release/harshilvagadiya/dev-env)](https://github.com/harshilvagadiya/dev-env/releases/latest)
[![MIT license](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

**Free up disk space from projects you’re taking a break from. Rebuild their dependencies when you pick them back up.**

Dev Env is a CLI and Codex skill for Windows, macOS, and Linux. It groups rebuildable project installs by technology, shares package caches between projects, and runs each ecosystem’s native package manager.

[Quick start](#quick-start) · [Package managers](docs/managers.md) · [Codex skill](#use-the-codex-skill) · [Contribute](CONTRIBUTING.md)

| Command | What it does |
| --- | --- |
| `plan` | Preview the detected stack and the dependency location. |
| `run` | Install missing dependencies and start your project. |
| `clean` | Preview the folders you can reclaim. Add `--apply` to remove them. |
| `managers` | List supported package managers and their storage modes. |

## Quick start

Dev Env needs Python 3.12 or newer and the native tools for the project you want to use. Python projects need [uv](https://docs.astral.sh/uv/getting-started/installation/). npm and pnpm projects need [Node.js](https://nodejs.org/en/download) and npm. Clone the repo or [download a release](https://github.com/harshilvagadiya/dev-env/releases/latest).

```sh
git clone https://github.com/harshilvagadiya/dev-env.git
```

On Windows, run from PowerShell. Dev Env uses PowerShell to create directory junctions.

```powershell
$DevEnv = (Resolve-Path '.\dev-env\dev-env.cmd').Path
$Project = 'C:\path\to\your-project'

& $DevEnv plan $Project
& $DevEnv run $Project -- npm run dev
```

On macOS and Linux, use the shell launcher. If you downloaded a ZIP, `sh "$dev_env"` also works without setting execute permissions.

```sh
dev_env="$PWD/dev-env/dev-env"
project="$HOME/projects/my-project"

"$dev_env" plan "$project"
"$dev_env" run "$project" -- npm run dev
```

Replace `npm run dev` with your project’s usual command, such as `python server.py` or `pnpm run dev`. Use `sync` to install without starting the app. Omit the project argument when running from its root.

### Supported projects

| Project | Dependency files and tooling |
| --- | --- |
| Python | `uv.lock`, `requirements.txt`, or `pyproject.toml` with uv. |
| JavaScript and TypeScript | npm, pnpm, Yarn, Bun, and Deno. |
| Native and backend | Cargo, Go Modules, Conan, vcpkg, Composer, Bundler, NuGet, Maven, and Gradle. |
| Mobile and other ecosystems | SwiftPM, Dart Pub, Flutter Pub, and Elixir Mix. |

Use `run --at frontend -- pnpm run dev` to target a component, `add --at api -- zod` to install a Node dependency, or `list` to see managed projects. Use `add --python` to select Python in a mixed-language project. For a requirements-based project, `add` records the package in `requirements.txt`. For a locked uv project, it delegates to `uv add`.

In a mixed-language repo, `run -- cargo run` prepares Cargo without installing the other ecosystems. `sync --manager cargo` refreshes just that manager. Use `managers --json` for a machine-readable capability list and see the [adapter guide](docs/managers.md) for each manager’s install and cleanup behavior.

## Use the Codex skill

The skill bundles the CLI and picks the correct launcher for your OS. In Codex, enter this prompt.

```text
Use $skill-installer to install https://github.com/harshilvagadiya/dev-env/tree/main/skills/dev-env
```

Then try this in a new turn.

```text
$dev-env Show where this project's dependencies would live and what I can reclaim when I stop working on it.
```

See the [skill instructions](skills/dev-env/SKILL.md) for the supported operations and cleanup workflow.

## Storage and cleanup

| OS | Default storage root |
| --- | --- |
| Windows | `%LOCALAPPDATA%\DevEnv` |
| macOS | `~/Library/Application Support/DevEnv` |
| Linux | `$XDG_DATA_HOME/dev-env` when set to an absolute path, otherwise `~/.local/share/dev-env` |

Set `DEV_ENV_ROOT` or use `--root <directory>` before the subcommand to choose a different folder. Use storage on the same filesystem as the project for external npm installs. Linux follows the [XDG base directory specification](https://specifications.freedesktop.org/basedir-spec/latest/).

```text
<storage root>/
  python/<project-id>/.venv/
  react/<project-id>/node_modules/
  fastify/<project-id>/virtual-store/
  fastify-react/<project-id>/api/node_modules/
  cargo/<project-id>/target/
  go/<project-id>/build/
  cache/
```

Standalone npm apps link the repo's `node_modules` to the central install using a junction on Windows or a symbolic link on macOS and Linux. pnpm apps can share package files through a central package store. Workspace installs and Next.js apps default to repo-local `node_modules` and use central caches. On macOS and Linux, npm dependencies linked to local paths also use a repo-local install. Move an unmanaged `node_modules` aside before the first install. You can keep an older Python `.venv` while you test the new one with `run`. For native adapters, `clean` removes project-owned central directories. Shared caches and files managed directly by the package manager follow that package manager’s cleanup commands.

```powershell
& $DevEnv clean $Project           # Preview dependency folders
& $DevEnv clean $Project --apply   # Remove the managed install
```

On macOS or Linux, use `"$dev_env" clean "$project"` and add `--apply` to remove the managed install. Stop the app before cleaning. Your next `run` or `sync` recreates the dependency install. The shared cache helps restore dependencies faster. To free cache space as well, point `uv cache clean --cache-dir`, `npm cache clean --force --cache`, or `pnpm store prune` with `PNPM_CONFIG_STORE_DIR` at the corresponding `uv`, `npm`, or `pnpm` folder under `<storage root>/cache`.

For a standalone Next.js app that supports external dependencies, `sync --external-next` puts its install in central storage. Configure `experimental.turbopackAdditionalRoots` to include `process.env.DEV_ENV_NODE_DEPENDENCIES` when present, and verify the app's normal build through `run`. Clean the old managed install before changing its layout. [Next.js Turbopack configuration](https://nextjs.org/docs/app/api-reference/config/next-config-js/turbopack#additional-roots-experimental)

## Contribute

Report a reproducible issue or propose an improvement. See the [contribution guide](CONTRIBUTING.md) for local tests and the [security policy](SECURITY.md) to report a vulnerability privately. Dev Env is released under the [MIT License](LICENSE).
