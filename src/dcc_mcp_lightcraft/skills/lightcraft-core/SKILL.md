---
name: lightcraft-core
description: >-
  Domain skill — run bounded headless command batches, inspect libraries, discover the command and method
  tables the installed LightCraft publishes, and drive the running LightCraft
  desktop app.
license: MIT
compatibility: "LightCraft CLI with runtime-discovered capabilities; dcc-mcp-core 0.20.44+"
allowed-tools: "python"
metadata:
  dcc-mcp:
    dcc: lightcraft
    layer: domain
    version: "0.1.0"
    search-hint: "lightcraft library_info list_lightcraft_commands list_lightcraft_controls list_control_methods ui_screenshot ui_inspect execute_lightcraft_command_batch"
    tags: "lightcraft,image,editing,raster,library,commands"
    tools: tools.yaml
---

# LightCraft Core

Inspect and drive [LightCraft](https://github.com/storytold/lightcraft), the
open-source image editor.

## Headless first

`library_info`, `list_lightcraft_commands`, `list_lightcraft_controls` and
`execute_lightcraft_command_batch` run through `lightcraft-cli` and need no window,
display server, or running app. This is the path to prefer: it is the only one
that works in CI and on a headless server.

## Discover, do not assume

LightCraft is pre-1.0 and its command table grows continuously. **Call
`list_lightcraft_commands` before assuming a command exists.** Discovery reads the table the installed host reports, not a catalog frozen at
adapter release time. New upstream commands become visible to discovery; the
batch tool never hardcodes a command id.

## Driving the live app

`ui_screenshot` and `ui_inspect` need the desktop app started with
`--control <port>` and `LIGHTCRAFT_CONTROL_PORT` set to the same port. When no
instance is attached these actions fail with guidance rather than returning an
empty result.

Unlike the sibling PhotoCraft adapter, LightCraft does not write its port to a
file: the port is the one you pass to `--control`, so it is configured rather
than discovered. The control server binds loopback only and has no
authentication; sending an `auth` frame is rejected as a malformed request, so
choose a port that does not collide with other local services.


## Bounded command batches

Use `execute_lightcraft_command_batch` to run up to 32 engine commands in one
headless `lightcraft-cli run` session. Each step is `{"command": <id>, "params":
{...}}`. Discover command ids and their parameter names with
`list_lightcraft_commands` first: the batch tool does not hardcode any id, and
there is no `doc.new` / `doc.open` document model. LightCraft state lives in a
library folder with `catalog.snap` / `catalog.log`, so commands such as
`library.info`, `photo.inspect`, `develop.controls` and `app.export` operate on
that library.

1. Discover the live command table, then build a short batch of at most 32 steps
   whose parameter objects are plain, finite JSON with no reference-like keys.
2. The batch is written to a temporary JSON-lines script and dispatched once with
   `--keep-going`. Each reply line is matched to its step by order.
3. A failed step does not stop later steps, but it is never retried automatically:
   an earlier step may already have changed the library. Inspect `completed_steps`
   and `failed_steps` before deciding what to run next. The report's `retry_safe`
   flag is always false for a dispatched batch.

This tool is not a general JSON-RPC bridge and does not expose the control
channel, GUI, or a document/layer/mask editing model. Command availability and
parameters are owned by upstream and discovered at call time.
