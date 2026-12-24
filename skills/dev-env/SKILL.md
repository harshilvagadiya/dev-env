---
name: dev-env
description: Use the bundled Windows Dev Env CLI to put Python virtual environments and npm or pnpm app dependencies in a central folder. Use when asked to plan, install, run, add dependencies, list, or reclaim space for a Dev Env-managed project.
---

# Manage development environments on Windows

Resolve `scripts/dev-env.cmd` relative to this skill directory and invoke it by full path in PowerShell. Pass the project root separately so the command works from another working directory. Python 3.12 or newer runs the launcher. Python projects also need `uv`. JavaScript projects need Node.js and npm. pnpm can be fetched through npm when needed.

Use `plan <project>` first for an unfamiliar project. It shows the detected stack and destination without installing anything. Keep the user's existing `DEV_ENV_ROOT` or pass `--root <directory>` before the subcommand when they select a location. The default is `%LOCALAPPDATA%\DevEnv`. External npm storage needs to be on the same drive as the project.

```powershell
& $launcher plan $project
& $launcher sync $project
& $launcher run $project -- python server.py
& $launcher run $project --at frontend -- npm run dev
& $launcher add $project --at api -- zod
& $launcher list
```

- Use the project's actual start script and package manager. `run` creates a missing environment and resyncs when tracked manifests change. `add --python` selects Python in a mixed-language project.
- Keep the default layout for Next.js and workspaces unless the user has configured external resolution. Next.js can share the download cache with a local `node_modules`. An external Next.js layout needs a resolver that includes `DEV_ENV_NODE_DEPENDENCIES`.
- If the CLI reports an unmanaged `node_modules`, leave it in place while reporting the conflict. An existing `.venv` can coexist with the environment selected by `run`.
- For cleanup, show `clean <project>` first. Run `clean <project> --apply` only for the project whose generated dependencies the user authorized removing. Stop a running project before cleaning it. Use the CLI for cleanup so it can check ownership and remove Windows junctions safely.
