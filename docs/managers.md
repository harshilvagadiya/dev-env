# Package manager support

Run `dev-env managers` for the list or `dev-env managers --json` for its machine-readable equivalent. On Windows, use `dev-env.cmd`.

| Manager ID | Native sync command | Project-owned storage | Shared cache | `add` |
| --- | --- | --- | --- | --- |
| `uv` | `uv sync --locked` or `uv pip install` | `.venv` | uv | Yes |
| `npm` | `npm ci` or `npm install` | `node_modules` with a link for compatible standalone projects | npm | Yes |
| `pnpm` | `pnpm install` | Virtual store for compatible standalone projects | pnpm store | Yes |
| `yarn` | `yarn install` | Native layout | Yarn cache | Yes |
| `bun` | `bun install` | Native layout | Bun cache | Yes |
| `deno` | `deno install` | Native layout | `DENO_DIR` | Yes |
| `cargo` | `cargo fetch` | Build target | Cargo home | Yes |
| `go` | `go mod download all` | Go build cache | Go module cache | Yes |
| `composer` | `composer install` | Native vendor layout | Composer cache | Yes |
| `bundler` | `bundle install` | Bundle gems | Bundler cache | Yes |
| `nuget` | `dotnet restore` | Native MSBuild outputs | NuGet packages and HTTP cache | Yes |
| `maven` | `mvn dependency:go-offline` | Native build outputs | Maven local repository | Manifest |
| `gradle` | `gradle dependencies` | Gradle project cache | Gradle user home | Manifest |
| `swiftpm` | `swift package resolve` | SwiftPM scratch directory | SwiftPM cache | Manifest |
| `dart` | `dart pub get` | Native package metadata | Pub cache | Yes |
| `flutter` | `flutter pub get` | Native package metadata | Pub cache | Yes |
| `mix` | `mix deps.get` | Mix dependencies and build directory | Mix defaults | Manifest |
| `conan` | `conan install . --build=missing` | Conan generator and build output folder | Conan defaults | Manifest |
| `vcpkg` | `vcpkg install` | Native manifest install layout | Binary and downloads caches | Manifest |

The table shows the default workflow. Dev Env uses locked or immutable installs where the adapter supports them and prefers existing Maven and Gradle wrappers. `Manifest` means you edit the project dependency file and run `sync`.

## Selection

Dev Env checks the project root and conventional app folders such as `api`, `frontend`, `apps/*`, `packages/*`, `services/*`, and `src/*`. npm and pnpm retain their workspace behavior. JavaScript detection uses `packageManager`, lockfiles, and Deno configuration to route a project to its adapter. For a project stored elsewhere, point Dev Env at that app’s root.

`sync` prepares the detected project. `sync --manager cargo` prepares only Cargo. With `run -- cargo run`, Dev Env recognizes the executable and prepares Cargo before launching it. Use `--at` for an app folder and `--manager` to choose a native adapter for an ambiguous command. Existing Python and npm/pnpm launch flows use their managed environment selection.

## Storage and native behavior

`plan` shows project-owned directories and shared caches. `clean --apply` removes the project-owned directories after verifying their ownership. Shared caches use ecosystem-specific cleanup. Cache-only adapters also leave their native directories to their own tools. Run Ruby programs with `bundle exec` to use the project's bundle. Gradle `dependencies` warms dependency metadata, and the selected build task pulls the artifacts it needs.

Conan uses the existing Conan configuration and default profile. Use the output path from `plan` when configuring a build that consumes its generated files. vcpkg keeps the standard manifest installation layout so its CMake integration can find it. [Conan install reference](https://docs.conan.io/2/reference/commands/install.html), [vcpkg manifest install reference](https://learn.microsoft.com/en-us/vcpkg/commands/install)

Cargo home and Gradle user home include user-level settings as well as caches. While running through Dev Env, configure private registry access using the manager’s project-level or environment settings. The configured storage does not copy credentials from the original home directory. [Cargo environment variables](https://doc.rust-lang.org/cargo/reference/environment-variables.html), [Gradle directory layout](https://docs.gradle.org/current/userguide/directory_layout.html)

The native sync commands can write or refresh normal project lockfiles. Package manager and SDK installation happens through their native installers. Machine-wide package tools such as APT, Homebrew, and WinGet operate at the system layer. Refer to the [adapter architecture](architecture.md) to extend the project-level catalog.
