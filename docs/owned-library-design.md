# Minimal independent LightCraft implementation boundary

This describes the independent candidate's owned-library admission boundary.
The approved target source is LightCraft0.14.0,
`03c88c166c054c009db2a47187d59991f6232b85`. No vendor was installed or run here.

## Public components and local responsibility

The eventual independent distribution is `dcc-mcp-lightcraft` with module
`dcc_mcp_lightcraft`, console command `dcc-mcp-lightcraft`, adapter entry point
`lightcraft` and Skill `lightcraft-core`. Source metadata is present; no remote
namespace or publication is created. It reuses public Core `DccServerBase`, `DccServerOptions`,
`AdapterReadinessBinder`, `HostExecutionBridge` and
`dcc_mcp_core.server.run_skill_script`, plus the official MCP SDK. The existing
shared DCC-MCP Runtime provides external Python. No per-app interpreter,
aggregate package, secondary asset transport or new shared framework is needed.

One Core standalone service should own one new native CLI session at a time,
using an OS-selected port, a real Core instance id and no desktop PID. Proposed
tools remain product-prefixed and accept logical file names. They must expose
only: inspect, import one staged PNG in copy mode into owned Originals, read
develop settings, set one finite exposure control, export one new PNG, and an
explicit close/fresh-reopen step. The full live MCP catalog may be described,
but generic commands, arbitrary settings JSON, crop/masks, external resources,
model/plugin/network calls, connect/control and user catalogs are not admitted.

The native command uses `mcp --headless --compact --library <fresh-library>`.
The release has no automation-root flags. Use the documented process-local
`LIGHTCRAFT_CONFIG_DIR` override, owned temporary files and no explicit
model-directory/network environment overrides. Discovery is not native
readiness, and neither file ownership nor this whitelist is an OS sandbox.

## Lock and closed-library evidence

The official library stores catalog.snap/catalog.log, presets/view/prefs JSON,
thumbs and copied Originals. Every top-level engine command journals changes;
normal Headless drop calls close_library. However Drop ignores that result, so
an exited process is not proof that persistence succeeded. Require
`library.info` readback of persistent=true, exact configured path, no lastError,
no unsavedError/unsavedOps, no damaged/torn load and no settings warnings before
close and after the fresh session. Independently read develop values and PNG
pixels after reopening the same work.

`library.info` does not expose the actual OS-lock-held boolean. Stderr silence
cannot prove a credible lock. The admission prototype therefore uses the
reviewed Linux profile only. After the official MCP identity handshake, it:

- Opens only the newly created library's lock and owner files through a pinned
  no-follow directory descriptor.
- Probes a nonblocking exclusive flock and requires it to be unavailable.
- Reads the bounded owner JSON, then proves its PID is a direct child of the
  adapter, its executable is the exact selected binary and its birth identity
  is unchanged. Public /proc metadata is used; no SDK private fields are read.
- First checks this adapter's own thread-child inventory before any PID read,
  then requires the child's fdinfo to prove an exclusive FLOCK on that same
  device/inode. An open descriptor alone is insufficient. No foreign process is
  attached, signalled, terminated or adopted.

After the official SDK completes shutdown, require that exact child to have
exited and the lock to be available. Seal bounded regular files and directory
identities in memory; no user-supplied manifest or approval flag creates the
reopen capability. Before the next explicit session, the complete closed tree
must still match. No lock file is removed. Unsupported lock behavior, another
live child, links, inode replacement, new files and byte changes revoke reuse.

This admission is not atomic against another process changing the files after
the check. A stricter hostile-peer/OS sandbox requirement would need a separately
reviewed host capability; it must not be claimed by the adapter.

The operator timeout is bounded to0.1–30seconds per SDK operation. The explicit
multi-phase reopen has a300-second hint; proof clients use a360-second transport
budget and never replay it after a timeout. The lifecycle action is an
adapter-owned typed operation, not an invented official native catalog tool.

## Tests and qualification still required

Portable unit tests exercise the fail-closed state machine and unsupported-lock
paths. Linux-only tests start a known Python fixture child and exercise actual
/proc ownership, held locks, explicit close/readmission, tree drift, aliases and
finite limits. They are not a fake vendor-success report.

The Core/SDK/tool-policy/PNG implementation is now in the independent source.
Passing its fixture tests still cannot qualify an official runtime. The
native CI must pin the exact official archive/license source and
checksums, import an original generated/qualified PNG, apply a predeclared
exposure change, export, close and freshly reopen the same owned library,
read back settings, export again and run independent pixel/dimension oracles.
Record native replies before assertions and cleanup errors separately. Core
AssetSync revision/conflict/materialization and a genuine existing consumer
are separate handoff acceptance steps, with all source hashes unchanged.

No RAW corpus, Lightroom XMP/catalog binary fidelity, ICC/OCIO equivalence,
AI weights, optional model offers, GUI or Windows/macOS native support is
claimed. LightCraft root code is MIT OR Apache-2.0; fonts, Apache-only SAM
components, CIE attribution, optional GPL3 RawNIND weights, SAM model terms
and ArtCraft marks retain their separate conditions.

Official sources: [MCP](https://github.com/storytold/lightcraft/blob/03c88c166c054c009db2a47187d59991f6232b85/docs/mcp.md),
[CLI](https://github.com/storytold/lightcraft/blob/03c88c166c054c009db2a47187d59991f6232b85/apps/lightcraft-cli/src/main.rs),
[Headless drop](https://github.com/storytold/lightcraft/blob/03c88c166c054c009db2a47187d59991f6232b85/crates/mcp/src/headless.rs),
[library info](https://github.com/storytold/lightcraft/blob/03c88c166c054c009db2a47187d59991f6232b85/crates/engine/src/cmd/library.rs),
[catalog lock](https://github.com/storytold/lightcraft/blob/03c88c166c054c009db2a47187d59991f6232b85/crates/catalog/src/lock.rs),
[isolated profile](https://github.com/storytold/lightcraft/blob/03c88c166c054c009db2a47187d59991f6232b85/docs/control-protocol.md#isolated-automation-profiles).
