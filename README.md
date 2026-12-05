# dcc-mcp-lightcraft

[LightCraft](https://github.com/storytold/lightcraft) adapter for the
[DCC Model Context Protocol](https://github.com/dcc-mcp) ecosystem. This is a
thin wrapper: it drives the host through public command surfaces discovered at
runtime and never mirrors LightCraft's command table in Python.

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
