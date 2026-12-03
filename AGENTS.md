# LightCraft DCC-MCP adapter

This repository contains a thin DCC-MCP adapter for LightCraft. The adapter
runs outside the host and drives LightCraft through its public command surfaces;
it is not a LightCraft fork and does not import LightCraft source.

## Architecture

- Core (`dcc-mcp-core`) owns the MCP service, Skill machinery, readiness and
  Gateway registration. The adapter composes it through `DccServerBase`.
- `lightcraft-cli` is the primary, headless surface. Command ids and develop
  controls are discovered at runtime (`commands --json`, `controls --json`);
  they are never mirrored as a hardcoded capability list in Python.
- The desktop app's loopback control channel (`lightcraft --control <port>`) is
  an optional surface for UI actions. It is unauthenticated upstream and bound
  to loopback; the adapter sends the real request as the first line and does not
  invent a token handshake.
- The control channel and CLI transport use only the Python standard library.
  Keep it that way: do not add a third-party MCP SDK to the default install.

## Conventions

- Code, comments, docstrings and commit messages are in English.
- Minimum Python is 3.9; CI covers 3.9 / 3.11 / 3.12 across Linux, macOS and
  Windows. Do not add a Python 3.7 job.
- Commit identity is repository-local: `loonghao <hal.long@outlook.com>`.
  Commit messages use Conventional Commit prefixes (`feat:`, `fix:`, `chore:`,
  `docs:`, `test:`) so release-please triggers.
- `src/dcc_mcp_lightcraft/__version__.py` keeps its
  `# x-release-please-version` annotation; the release updater depends on it.
- Tests do not require an installed LightCraft. Stub host detection at the leaf
  seams (`_which`, `_search_dirs`, `cli_version`), never `host.probe`, because
  `doctor` binds `probe` at import time. Fixtures that must look executable on
  POSIX need `chmod(mode | 0o111)`.

## Scope

- Do not add a publisher, a shared runtime framework, or a dependency on a
  sibling Craft adapter package.
- Upstream's own MCP server (`lightcraft-cli mcp`) stays authoritative for
  LightCraft-native tooling; this layer exists to give DCC-MCP a uniform
  adapter contract and cross-application workflows.
- Command ids, version numbers and tool counts are never asserted exactly in
  tests; read them from the host at call time instead.
