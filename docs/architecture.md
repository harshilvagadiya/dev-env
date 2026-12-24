# Dev Env adapter architecture

## Responsibilities

| Module | Responsibility |
| --- | --- |
| `dev_env.py` | CLI, project lifecycle, locking, the Python and npm/pnpm compatibility flows, and persistent install state. |
| `dev_env_adapters.py` | Manifest discovery, registered capabilities, native commands, lockfile flags, and wrapper selection. |
| `dev_env_native.py` | Converts adapter storage declarations into scoped environment variables or command options. Tracks ownership, invokes the manager, and removes only managed directories. |
| `dev_env_platform.py` | Filesystem validation, deletion, and subprocess helpers used across installers. |

The CLI stores the project path and relative component directories. An adapter is identified by its registered name and directory. Configuration stays in Dev Env’s code, so project manifests identify an ecosystem without supplying arbitrary Dev Env actions. The native manager still runs its usual project scripts and configuration. Work with projects you trust.

The existing state format remains valid. The `native` and `native_ready` fields appear when a project uses this adapter layer. Native readiness is tracked per manager and component. A failed install clears that adapter’s readiness so the next `run` retries it. The project lock covers discovery-to-install work and the launched application, preventing another Dev Env process from cleaning the same project concurrently.

## Add an adapter

1. Verify the native installation, lockfile, and cache behavior against the tool’s documentation.
2. Register the command, tracked manifest inputs, and optional `add` command in `ADAPTERS`. Add a discovery rule based on a characteristic manifest. Keep workspace installs at the workspace root when the manager requires it.
3. Declare each path as a shared cache or project-owned directory. A shared cache can serve multiple projects, so its manager controls pruning. Only declare a project-owned directory when the manager can actually place its dependency or build data there. Treat the manager’s native layout as cache-only when preserving its expected project paths requires it.
4. Verify discovery, command arguments, and the ownership boundary. Add a native execution test where the toolchain is available and update the [support matrix](managers.md).
