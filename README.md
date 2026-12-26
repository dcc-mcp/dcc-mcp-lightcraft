# dcc-mcp-lightcraft

[LightCraft](https://github.com/storytold/lightcraft) adapter for the
[DCC Model Context Protocol](https://github.com/dcc-mcp) ecosystem. This is a
thin wrapper: it drives the host through public command surfaces discovered at
runtime and never mirrors LightCraft's command table in Python.

<!-- dcc-mcp-coverage-pointer:start -->
<!-- Generated from dcc-mcp-catalog.yml by scripts/generate_adapter_pointer.py in dcc-mcp/dcc-mcp-core. Do not edit by hand. -->
## Part of the DCC Buddy host matrix

**dcc-mcp-lightcraft** — Experimental LightCraft adapter with native CLI discovery,
bounded headless photo workflows, and optional loopback desktop control; desktop and Web
acceptance remain unqualified.

It is one of **51 host adapters** in the DCC Buddy catalog. Every adapter speaks the
same MCP protocol and builds on the same core runtime contract; each one exposes the
tools its own host needs on top of that.

- [All host adapters and install metadata](https://dcc-mcp.github.io/ecosystem)
- [Host matrix on the core README](https://github.com/dcc-mcp/dcc-mcp-core#readme)
- [Showcase](https://dcc-mcp.github.io/showcase)

This block is generated from the catalog entry in
[`dcc-mcp-catalog.yml`](https://github.com/dcc-mcp/dcc-mcp-core/blob/main/dcc-mcp-catalog.yml).
Re-run the generator after changing the catalog.
<!-- dcc-mcp-coverage-pointer:end -->

## What it does

- Starts a normal MCP server (`dcc-mcp-lightcraft`) that registers as a DCC
  adapter with Core. Agent tools use Core's Skill machinery.
- Drives a headless `lightcraft-cli` subprocess for command discovery
  (`commands --json`, `controls --json`) and one-shot work (`run`, including
  `run --script`). No window, display server, or control channel is needed.
- Optionally attaches to a running LightCraft desktop app through its loopback
  JSON-lines control channel (`lightcraft --control <port>`), for UI-driven
  actions such as `ui.inspect` and `ui.screenshot`.

The command set is discovered from the installed host at call time. Upstream
ships continuously, so no command id or version is hardcoded as a capability
list. The only stdlib HTTP/socket code is the loopback control client; the
default install has no third-party transport dependency.

## LightCraft already ships an MCP server. Why install this layer?

LightCraft has its own stdio MCP server (`lightcraft-cli mcp`, crate
`lightcraft-mcp`) that exposes its photo-developing tools directly. That server
is the right way to talk to LightCraft *as an application*. This adapter does
not replace it; it solves a different, ecosystem-level problem:

- **One uniform adapter contract.** Core consumers see the same registration,
  readiness reporting, Skill layout, Install SOP, doctor, and tool prefixes
  (`lightcraft_core__*`) as every other DCC-MCP adapter. An agent that already
  speaks DCC-MCP gets LightCraft without a second integration.
- **Cross-application workflows.** The value is coordinating LightCraft with
  other connected DCCs, not controlling any one app in isolation. A DCC-MCP
  tool can be composed with tools from other adapters in one session.
- **Shared lifecycle and diagnostics.** `doctor`, the Install SOP report,
  readiness binding, Gateway registration, and host discovery follow the same
  conventions as the other adapter repositories.
- **A stable identity for a moving host.** The adapter keeps a stable tool
  surface while forwarding command discovery to whichever LightCraft version
  is installed. Upstream's own server speaks LightCraft-native concepts; this
  layer translates them into the shared DCC-MCP vocabulary.

If your only goal is to script LightCraft itself, use `lightcraft-cli mcp`
directly. If your goal is to include LightCraft in a DCC-MCP agent workflow,
install this package.

## Quick start

Install and enable the adapter with the DCC-MCP CLI. This is the supported
path for every DCC-MCP adapter; direct pip installs remain available for
development and container builds.

```bash
# Linux / macOS
curl -fL https://raw.githubusercontent.com/dcc-mcp/dcc-mcp-cli/main/scripts/install-cli.sh -o install-cli.sh
cat install-cli.sh
sh ./install-cli.sh
```

```powershell
# Windows PowerShell
Invoke-WebRequest https://raw.githubusercontent.com/dcc-mcp/dcc-mcp-cli/main/scripts/install-cli.ps1 -OutFile .\install-cli.ps1
Get-Content -Raw .\install-cli.ps1
& .\install-cli.ps1
```

Keep the CLI current with `dccmcp update check` and `dccmcp update apply`.
Discover the adapter before executing an installation; review the returned
JSON plan first:

```bash
dccmcp dcc-types
dccmcp list
dccmcp search --query "lightcraft photo exposure" --dcc-type lightcraft
dccmcp describe <tool-slug>
dccmcp install --dcc-type lightcraft --json
dccmcp install --dcc-type lightcraft --execute --json
```

After installation, check the adapter and start its MCP server:

```bash
python -m dcc_mcp_lightcraft.doctor --json
dcc-mcp-lightcraft serve
```

Point the adapter at a non-PATH host with `LIGHTCRAFT_CLI` (CLI path) or
`LIGHTCRAFT_APP` (desktop app path). For UI actions, start
`lightcraft --control 7980` and set `LIGHTCRAFT_CONTROL_PORT=7980`. The control
port is loopback-only and **unauthenticated** upstream, so enable it only when
needed; the adapter never invents a token handshake.

### Environment variables

| Variable | Purpose |
| --- | --- |
| `LIGHTCRAFT_CLI` | Full path to `lightcraft-cli` when it is not on PATH |
| `LIGHTCRAFT_APP` | Full path to the desktop app when it is not on PATH |
| `LIGHTCRAFT_CONTROL_PORT` | Port of a running app started with `--control <port>` |
| `LIGHTCRAFT_CONFIG_DIR` | Optional settings-directory override |
| `LIGHTCRAFT_LIBRARY` | Optional default library path |

## Compatibility and qualification scope

`dcc-mcp-lightcraft` `0.3.0` is **alpha** (`Development Status :: 3 - Alpha`). It
supersedes the early `0.1.0.dev0` SDK-required draft prototype while preserving
its owned-library isolation and qualification-receipt contract on top of the
stdlib-only `CliTransport` and `ControlChannel` surfaces (`requires-python >=3.9`,
`dcc-mcp-core>=0.22.2,<1.0.0`).

- **Target upstream release:** [storytold/lightcraft `v0.24.0`](https://github.com/storytold/lightcraft/releases/tag/v0.24.0)
  (catalog format `30`, one-way upgrade from `17`; older releases refuse to open
  upgraded libraries; upstream `#2551` restricts `Edit In` automation to the
  editor configured in Settings or PhotoCraft).
- **Upstream headless coverage snapshot (RFC-0052):** `197 yes`, `0 no`,
  `0 partial`, `392 unknown` across `589` rows in upstream's
  [parity checklist](https://github.com/storytold/lightcraft/blob/v0.24.0/docs/parity-checklist.md)
  at `v0.24.0`.
- **Qualification receipt:** See [runtime-qualification.json](docs/runtime-qualification.json)
  for pinned release hashes, adapter contract details, and exact verification
  status.
- **Verified vs. unverified scope:**
  - Prior CI contract runs verified `lightcraft-cli` `v0.22.0` discovery
    (`commands --json`, `controls --json`) and `library.info`; the initial
    `v0.24.0` CI contract run confirmed binary checksum, `commands` (`487`),
    `controls` (`159`, including `light.exposure`), and isolated `library.info`.
  - `v0.24.0` live discovery, isolated `library.info` (`persistent: true`),
    `develop.set`/`develop.get` exposure round trip via `--import`, top-level
    `--help` listing `mcp`, and `lightcraft-cli mcp --headless` JSON-RPC 2.0
    `initialize` handshake are wired in the `native-cli` job in the
    [CI workflow](.github/workflows/ci.yml) and awaiting a green CI run.
  - Not yet live-verified on `v0.24.0`: desktop `--control` UI actions, RAW
    camera corpus, Lightroom catalog parity, ICC/OCIO equivalence, and optional
    AI models/weights.
- **Catalog registration:** Tracked separately in `dcc-mcp-core` rather than in
  this repository.

## Development

Direct source installs are for development only; production users should use
the `dccmcp` commands above.

```bash
python -m pip install -e ".[dev]"
python -m pytest
ruff check src tests scripts
```

See [`AGENTS.md`](AGENTS.md) for repository conventions.

## License

MIT. LightCraft itself is dual-licensed by its authors; this adapter contains
no LightCraft source.
