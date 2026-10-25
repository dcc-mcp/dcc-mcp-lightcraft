# DCC-MCP LightCraft adapter candidate

An independent Core-backed Python adapter for a bounded LightCraft photo-library
and exposure workflow. Public Core owns standalone HTTP/MCP, readiness and
Skills; the official MCP SDK owns one native stdio child. The application keeps
editing, rendering and library formats. This unpublished development candidate
does not install a runtime/editor or depend on another product adapter.

Python3.10+ and Core0.20.44–0.20.x are required. Reuse an approved shared
DCC-MCP Runtime profile. Native ownership currently requires Linux /proc and
exclusive POSIX locks; other platforms support package/info/doctor only.
Source reuse is local for independent maintenance; future SDK extraction is
separate work. No Craft import or distribution dependency exists.

The service creates fresh library/configuration/temp paths beneath a dedicated
existing workspace and accepts one staged static RGB8 PNG. Ordinary bounded
tEXt metadata is preserved byte-for-byte; profiles, animation and unreviewed
resource chunks are refused. No caller library path or user catalog is accepted.
Readiness requires the official MCP identity plus the adapter's own direct child
with matching executable, birth and actual exclusive FLOCK device/inode record.
Only public OS metadata is used, after checking this adapter's child inventory.

Load `lightcraft-core`. Native calls admit one copy-mode import, inspection,
get_develop, scalar exposure, one-image query, new PNG export and run_command
only for library.info. The adapter supplies PNG8/sRGB/no-metadata/no-sharpen/
no-Photos options. Exports never replace a published file. Unknown results
revoke reuse and edits/output names are not replayed.

`reopen_owned_library` explicitly closes the owned SDK child, seals the bounded
closed tree with hashes/inodes, and starts a fresh child on that same unchanged
library. It accepts no external manifest. Normal LightCraft shutdown removes
its owner metadata and retains catalog.lock. This adapter never deletes locks,
adopts or kills foreign processes. Healthy persistence/load and copied-original
readback are required before/after reopening; a seal alone is no persistence
proof. No automation-root flags exist in this release: file ownership/policy
are not an OS sandbox against hostile concurrent file changes.

The fixed original source, settings and pixel contract are in
[docs/native-contract.md](docs/native-contract.md); exact official archive,
CLI and license hashes are in [docs/runtime-qualification.json](docs/runtime-qualification.json).
Ordinary tests use known Python fixture children and actual SDK/Core routing,
not a vendor application. Genuine qualification is a separate Linux CI job.

```sh
dcc-mcp-lightcraft info
dcc-mcp-lightcraft doctor --cli /absolute/path/lightcraft-cli
dcc-mcp-lightcraft serve --cli /absolute/path/lightcraft-cli --workspace /work/outputs --input original.png=/work/input.png
```

Doctor reads bounded CLI/Launcher location hints; it does not execute or prove
provenance. Use an already approved official CLI. No GUI, RAW corpus, AI
weights, models, plugins, remote denoise, Lightroom catalog/XMP fidelity or
ICC/OCIO equivalence is claimed. Core FileAssetSyncStore supplies cross-tool
revisions; the actual consumer retains separate import/color validation.

This is0.1.0.dev0, not a published stable package. No publisher, release workflow,
upload, tag, merge or public visibility change is included. Adapter code is MIT;
LightCraft's separate MIT/Apache/NOTICE, Apache-only SAM components, CIE/OFL,
optional weight terms and ArtCraft marks remain separate. No vendor binaries,
fonts or model weights ship in this distribution.
