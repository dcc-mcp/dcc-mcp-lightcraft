# Original LightCraft exposure and owned-library persistence contract

This contract is declared before a vendor run. Local work has inspected the
exact official archive, CLI bytes and source licenses but has **not executed
LightCraft**. Actual qualification is a separate opt-in Linux CI job. Passing
the offline script/oracle tests does not establish native readiness.

## Exact runtime and original source

The only accepted runtime is LightCraft **v0.14.0** from source
`03c88c166c054c009db2a47187d59991f6232b85`. The fixed release receipt is
`docs/runtime-qualification.json`. The official Linux x86_64 tar is110659593B,
SHA-256 `b8233b9373d6e99b1180c1c39fdcb13d49c441f80092770831fab195c4c4fda2`.
The unique regular CLI member is105156208B,
SHA-256 `746152e432ecde6618101428f5954e3cdb2a3c2c5169ea66786ea52da658e353`.
`fetch_qualification_runtime.py` checks the current tag commit, archive length,
fixed archive/checksum-file digests, one unambiguous official checksum entry
and the bounded regular CLI member before publishing its provenance receipt.
It extracts no desktop installation and never starts the CLI itself.

The original image is generated entirely by `make_source_png()`:128×96 RGB8,
four32-pixel vertical bands, respectively (32,32,32), (64,64,64), (96,96,96),
and (80,48,24). It includes ordinary Title and Software tEXt chunks. There is
no external photograph, model, font or color profile in the source. A stored
DEFLATE block keeps bytes independent of zlib compression revisions. The
source is **37131B**, SHA-256
`04a5e064a302defed7868ea05de5dbd6dd685cfc4f078f4b1895c5db22ceb928`.
The source and contract are written before constructing/starting a native
session. Source metadata is retained verbatim, including the copied Originals
file; it is not stripped or regenerated to make admission pass.

## Actual control and persistence sequence

Use one genuine Core standalone instance, load the packaged `lightcraft-core`
Skill, then discover current tools through `tools/list`. Resolve each required
bare or qualified name uniquely; do not infer names from a load-skill slug.
The MCP/HTTP proof client neither retries requests nor implements native stdio.
Production owns the official Python MCP SDK and only its new headless child.

The case requests14 business operations through Core's native_call; internal
ownership/persistence guard reads and initialization RPCs are additional. The
requested operations are: initial library.info; import the staged PNG in copy
mode; query its catalog record; set exposure0; read full settings; export the
baseline; set exposure+0.5; read full settings; export the developed PNG; read
library.info; after the explicit fresh-native reopen, read library.info and
the catalog record, read full settings and export again. The public
`reopen_owned_library` tool is one additional adapter action in the same Core
instance. It is not an automatic retry or a second Core instance taking a
library path. No arbitrary catalog, existing lock, old process, desktop,
generic command, model, plugin, RAW corpus or remote-denoise API is used.

The same process-owned library and isolated `LIGHTCRAFT_CONFIG_DIR` remain
in use. Native phase receipts must prove two different PID/birth identities,
each a direct child of the adapter with the exact selected executable and
credible OS-lock ownership. Unsupported locking is a failure. A close result
does not alone prove persistence: the fresh process must read the same one
photo, dimensions, journal sequence and complete edited settings. Require
library.info persistent=true, the exact configured path, no lastError or
unsavedError, zero unsavedOps, no settingsWarnings, null load.damaged and zero
load.tornBytes. Source and original-copy digests must remain unchanged.

Exports have fixed PNG format, full-size geometry,8-bit sRGB output and no
user metadata or after-export operation. Upstream encodes opaque photo PNGs
as RGB, with a generated named-space ICC profile and ppi even when metadata is
none; opaque RGBA8 is also independently decodable by this contract. Export
publication must remain create-new beneath the operator output root, with
independent receipt hash/size verification.

## Predeclared pixel oracle

Independent Pillow decoding requires128×96 RGB/RGBA8 and fully opaque alpha.
Across all12288 pixels/36864 channels, positive exposure may darken no channel
by more than1 and increase no channel by more than64. Each fixed patch's
interior (a declared2-pixel margin) must be uniform; gray patches remain
neutral within2 values and retain ascending mean gaps of at least8. The
orange patch retains R>G>B, each adjacent mean gap at least4. Every patch and
channel must brighten by between2 and64 on average. These thresholds are
fixed before the run and are not adapted to observed output.

The new original PNG uses the audited current rendering process2. Only
light.exposure changes from0 to0.5 in the complete develop-settings JSON.
After fresh native reopening, all settings must exactly equal the edited
settings and the developed/reopened PNG files must be byte-identical. Both
full decoded arrays and PNG/profile metadata digests remain in evidence.
The oracle establishes this bounded exposure response and persistence. It
does not measure Lightroom pixel equivalence, arbitrary camera RAW color,
XMP/catalog exchange, ICC/OCIO transforms, real-window behavior or complete
LightCraft feature coverage.

## Cross-tool handoff and evidence

Publish the reopened image through actual Core `FileAssetSyncStore`. Require
revision1 with the exact digest, a rejected stale expected revision without
head changes, a path-free manifest, and exact-byte materialization beneath
the configured consumer root. The current script explicitly marks a second
application consumer as unqualified; materializing a file is not application
import/render evidence. A future genuine Photo/Film/Pdf consumer is a distinct
acceptance step using its existing independent adapter and audited CLI.

Every Core/native return or error is recorded before assertions. The report
preserves primary errors and cleanup errors independently. Native scripts
write a failed report on workflow exceptions and never turn cleanup into a
success. Keep original PNG, predeclared contract, before/after settings,
native raw replies, phase/lock receipts, baseline/developed/reopened PNGs,
closed-library files and Core AssetSync records. CI artifact upload must use
`include-hidden-files: true` so the newly owned hidden library survives the
evidence transfer; do not upload vendor executables or credentials.

Suggested CI steps (only after the adapter source and ordinary tests pass):

```sh
python scripts/fetch_qualification_runtime.py --output evidence/runtime
python scripts/native_acceptance.py \
  --lightcraft-cli evidence/runtime/lightcraft-cli \
  --runtime-provenance evidence/runtime/provenance.json \
  --output evidence/native-lightcraft
```

Use a fresh output directory; the fetch step alone receives the already
authorized ephemeral GitHub read token. Do not pass it to a build backend or
create a persistent token, publisher, tag, release or new model authorization.
