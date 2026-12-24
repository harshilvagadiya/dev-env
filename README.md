# Dev Env

Install and rebuild development dependencies on demand on Windows, macOS, and Linux. Dev Env groups installs under a central storage folder by technology and project so inactive projects can free up disk space.

## Use the CLI

Install Python 3.12 or newer. Install [uv](https://docs.astral.sh/uv/getting-started/installation/) for Python projects and [Node.js](https://nodejs.org/en/download) with npm for JavaScript projects. Clone the repo using Git.

```sh
git clone https://github.com/harshilvagadiya/dev-env.git
```

On Windows, run from PowerShell. Dev Env uses PowerShell to create directory junctions.

```powershell
$DevEnv = (Resolve-Path '.\dev-env\dev-env.cmd').Path
$Project = 'C:\path\to\your-project'

& $DevEnv plan $Project
& $DevEnv sync $Project
```

On macOS and Linux, use the shell launcher. If you downloaded a ZIP, `sh "$dev_env"` also works without setting execute permissions.

```sh
dev_env="$PWD/dev-env/dev-env"
project="$HOME/projects/my-project"

"$dev_env" plan "$project"
"$dev_env" sync "$project"
"$dev_env" run "$project" -- npm run dev
```

`plan` shows the destination. `sync` installs the dependencies. Use `run` to install missing dependencies automatically and start the app. Omit the project argument when running from its root.

```powershell
& $DevEnv run $Project -- python server.py
& $DevEnv run $Project -- npm run dev
& $DevEnv run $Project --at frontend -- pnpm run dev
& $DevEnv add $Project --at api -- zod
& $DevEnv list
```

Select the command that matches your project. `--at` selects a component from the project root. `add --python` selects Python in a mixed-language project. Python supports `uv.lock`, `requirements.txt`, and dependencies declared in `pyproject.toml`. For a requirements-based project, `add` records a newly installed requirement in `requirements.txt`. For a uv project it delegates to `uv add`. JavaScript projects use their own npm or pnpm manifest and lockfile.

## Use the Codex skill

In Codex, ask:

```text
Use $skill-installer to install https://github.com/harshilvagadiya/dev-env/tree/main/skills/dev-env
```

Then use `$dev-env` in a new turn. For example, ask it to show the environment plan for your repo, start your Fastify app, or preview the dependency folders you can reclaim. The [skill](skills/dev-env/SKILL.md) includes the CLI, so it also works without a separate clone.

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
  cache/
```

Standalone npm apps link the repo's `node_modules` to the central install using a junction on Windows or a symbolic link on macOS and Linux. pnpm apps can share package files through a central package store. Workspace installs and Next.js apps default to repo-local `node_modules` and use central caches. On macOS and Linux, npm dependencies linked to local paths also use a repo-local install. Move an unmanaged `node_modules` aside before the first install. You can keep an older Python `.venv` while you test the new one with `run`.

```powershell
& $DevEnv clean $Project           # Preview dependency folders
& $DevEnv clean $Project --apply   # Remove the managed install
```

On macOS or Linux, use `"$dev_env" clean "$project"` and add `--apply` to remove the managed install. Stop the app before cleaning. Your next `run` or `sync` recreates the dependency install. The shared cache helps restore dependencies faster. To free cache space as well, point `uv cache clean --cache-dir`, `npm cache clean --force --cache`, or `pnpm store prune` with `PNPM_CONFIG_STORE_DIR` at the corresponding `uv`, `npm`, or `pnpm` folder under `<storage root>/cache`.

For a standalone Next.js app that supports external dependencies, `sync --external-next` puts its install in central storage. Configure `experimental.turbopackAdditionalRoots` to include `process.env.DEV_ENV_NODE_DEPENDENCIES` when present, and verify the app's normal build through `run`. Clean the old managed install before changing its layout. [Next.js Turbopack configuration](https://nextjs.org/docs/app/api-reference/config/next-config-js/turbopack#additional-roots-experimental)
