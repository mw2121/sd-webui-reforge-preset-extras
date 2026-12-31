# Preset Extras contributor entry point

@AGENTS.md

Use the repository-wide rules in [AGENTS.md](AGENTS.md). Read the [developer guide](docs/DEVELOPMENT.md) before changing a native event or the storage format.

The local command is `python -B -m unittest discover -s tests -v`. Set `REFORGE_ROOT` to a disposable checkout of the pinned upstream source to include the native host contracts. A run with skipped host tests is incomplete for integration work. Keep the live suite on a fresh hosted runner and review its logs before release.

For a handoff, identify the tested revision, failing test that motivated the change, resulting behavior, independent review outcomes, and outstanding limitations. Keep user-facing setup instructions in [README.md](README.md).
