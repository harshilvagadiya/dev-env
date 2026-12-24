---
name: dev-env
description: Use the bundled Dev Env CLI on Windows, macOS, or Linux to manage per-project dependency installs and shared caches across Python, Node.js, Rust, Go, JVM, .NET, and other supported ecosystems. Use when asked to plan, sync, run, add packages, list supported managers, or reclaim space with Dev Env.
---

# Manage development environments

Choose the launcher for the OS where commands execute, including Linux for WSL. On Windows invoke `scripts/dev-env.cmd` by full path in PowerShell. On macOS and Linux invoke `sh` with the full path to `scripts/dev-env`; `sh` also works when a downloaded skill has no executable bit. Resolve both paths relative to this skill directory. Python 3.12 or newer runs the launcher. Use `managers --json` to discover available adapters and whether each uses managed storage or a shared cache. The project needs its native toolchain on `PATH`.

Pass the project root when working from another directory. Start with `plan <project>` to show the detected stack and destination. Respect `DEV_ENV_ROOT` or pass `--root <directory>` before the subcommand if the user selects storage. The defaults are `%LOCALAPPDATA%\DevEnv` on Windows, `~/Library/Application Support/DevEnv` on macOS, and `${XDG_DATA_HOME:-$HOME/.local/share}/dev-env` on Linux. External npm installs need the project and storage on the same filesystem.

- Use `sync <project>` to install, `run <project> -- <command>` to install on demand and start, `add <project> -- <package>` to add a dependency, and `list` to show managed projects. `--at frontend` selects a component inside a repo. `add --python` selects Python in a mixed-language project.
- Running a recognized native command selects its matching adapter. Use `--manager cargo` (or another native adapter ID) to select an ecosystem explicitly, including for `sync` in a mixed repo. A manager with `add: false` expects manifest edits followed by `sync`.
- Use the project's own start script and package manager. A managed Python environment exposes `python` on every supported OS.
- Next.js and workspace installs keep repo-local `node_modules` by default and share cached downloads. External Next.js dependencies require the resolver to include `DEV_ENV_NODE_DEPENDENCIES`.
- If the CLI reports an unmanaged `node_modules`, leave it in place and report the conflict. An existing `.venv` can coexist with the environment selected by `run`.
- Use `clean <project>` to preview. Stop the app before using `clean <project> --apply` for the project the user has authorized cleaning. The CLI checks ownership before removing project-specific directories or links. Cache-only adapters use shared storage and the native tool's install layout. Use the package manager's own commands for cleanup of that storage.
