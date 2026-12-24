# Dev Env for Windows

Install and rebuild development dependencies on demand. Dev Env groups installs under a central storage folder by technology and project so inactive projects can free up disk space.

## Use the CLI

Install Python 3.12 or newer. Install [uv](https://docs.astral.sh/uv/getting-started/installation/) for Python projects and [Node.js](https://nodejs.org/en/download) with npm for JavaScript projects. Git is needed to clone the repo. PowerShell is used for Windows directory junctions.

```powershell
git clone https://github.com/harshilvagadiya/dev-env.git
$DevEnv = (Resolve-Path '.\dev-env\dev-env.cmd').Path
$Project = 'C:\path\to\your-project'

& $DevEnv plan $Project
& $DevEnv sync $Project
```

`plan` shows the destination. `sync` installs the dependencies. Use `run` to install missing dependencies automatically and start the app. Omit `$Project` when running from the project root.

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

The default root is `%LOCALAPPDATA%\DevEnv`. Set `DEV_ENV_ROOT` or use `--root <directory>` before the subcommand to pick a different folder. Choose storage on the same drive as the project when using an external npm install.

```text
%LOCALAPPDATA%\DevEnv\
  python\<project-id>\.venv\
  react\<project-id>\node_modules\
  fastify\<project-id>\virtual-store\
  fastify-react\<project-id>\api\node_modules\
  cache\
```

Standalone npm apps use a Windows junction from the repo's `node_modules` to the finished central install. pnpm apps can share package files through a central package store. Workspace installs and Next.js apps default to repo-local `node_modules` and use central caches. Move an unmanaged `node_modules` aside before the first install. You can keep an older Python `.venv` while you test the new one with `run`.

```powershell
& $DevEnv clean $Project           # Preview dependency folders
& $DevEnv clean $Project --apply   # Remove the managed install
```

Stop the app before cleaning. Your next `run` or `sync` recreates the dependency install. The cache helps restore dependencies faster. For additional space, use `uv cache clean --cache-dir <root>\cache\uv`, `npm cache clean --force --cache <root>\cache\npm`, or `pnpm store prune` with `PNPM_CONFIG_STORE_DIR` set to `<root>\cache\pnpm`.

For a standalone Next.js app that supports external dependencies, `sync --external-next` puts its install in central storage. Configure `experimental.turbopackAdditionalRoots` to include `process.env.DEV_ENV_NODE_DEPENDENCIES` when present, and verify the app's normal build through `run`. Clean the old managed install before changing its layout. [Next.js Turbopack configuration](https://nextjs.org/docs/app/api-reference/config/next-config-js/turbopack#additional-roots-experimental)
