# Contributing to Dev Env

Open a GitHub issue for a bug or a proposed feature. For a bug, include your OS, the language and package manager versions, the Dev Env command, and the smallest project that reproduces the behavior. Check the [security policy](SECURITY.md) for private vulnerability reports.

## Develop and test

1. Fork and clone the repo. Create a branch for the change.
2. Install Python 3.12 or newer, uv, and Node.js with npm.
3. Run the smoke tests from the repo root.

```sh
python -B -m unittest discover -s tests -v
```

Use `python3` if your system exposes Python under that name. The tests create temporary projects and use public package registries. GitHub Actions runs the same suite on Windows, macOS, and Ubuntu.

With the appropriate SDK installed, run an adapter’s real-tool smoke test directly, for example `python -B tests/native_smoke.py NativeSmoke.test_go`.

The canonical CLI is [dev_env.py](skills/dev-env/scripts/dev_env.py). The launchers in the repo and skill both call that implementation. For package manager changes, see the [adapter architecture](docs/architecture.md) and update the [support matrix](docs/managers.md) and [skill instructions](skills/dev-env/SKILL.md).

In your pull request, describe the user-facing change and the tests you ran. For changes to links, cleanup, or install locations, include the tested OS and how you checked that cleanup only removed managed dependencies.
