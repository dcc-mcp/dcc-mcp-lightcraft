---
name: lightcraft-core
description: Import one original PNG, adjust exposure, export and explicitly reopen only the service-owned LightCraft library through the official headless MCP engine.
compatibility: Python 3.10+; official MCP SDK; approved shared DCC-MCP Runtime; Linux native ownership profile
metadata:
  dcc-mcp:
    dcc: lightcraft
    layer: application
    version: "0.1.0"
    requires_in_process: true
    tools: tools.yaml
    tags: [pipeline]
---

Select the LightCraft standalone instance and load this Skill. Read
native_tools/native_describe for the actual installed schemas. Discovery marks
the callable subset; it does not grant every official command execution.

Configure exactly one static RGB8 PNG with the operator-owned --input mapping
before service startup. native_call admits import {paths:[logical.png]} once,
get_develop {id}, set_develop {id,values:{light.exposure:number}}, export
{id,path:new.png}, doc_inspect, one-image query_photos, and run_command only
for the read-only library.info command. The adapter supplies copy/import and
PNG/sRGB8/no-metadata/no-sharpen/no-Photos export options. Exports never replace
a published file. Inputs must be logical basenames, never absolute paths.

reopen_owned_library explicitly closes this service's verified SDK child and
starts a fresh process on its same freshly created owned library, only after
the closed file tree matches its in-memory snapshot. No caller library path,
external snapshot, existing catalog or approval flag is accepted. A timeout,
EOF, unknown write outcome or failed readback revokes reuse; never replay an
edit or create a replacement session to conceal the failed result.

Only the reviewed Linux /proc, same-child birth/executable and exclusive-lock
proof is supported. Every process and settings/library/temp path is owned by
this service. No lock file is removed or foreign process attached or killed.
The official release has no automation roots: this adapter's bounded policy
and admission are not an OS sandbox against hostile local file changes.

No GUI, RAW camera corpus, AI weights, model download, remote denoise, plugins,
Lightroom catalog/XMP compatibility or ICC/OCIO equivalence is implied. Reuse
Core FileAssetSyncStore for checked image revisions; each consumer still owns
its import, color and format validation. Native qualification remains separate
from the unit-test fixture and package build evidence.
