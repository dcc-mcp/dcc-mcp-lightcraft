# Reconstructible state recipe, not a portable native library

This separate case qualifies a small source/recipe package. It does not make the
retained diagnostic LightCraft library portable, change the production adapter,
or import an existing catalog. Original photo identity and edit history are not
preserved. New catalogs contain the engine's normal destination-local absolute
paths; those catalogs remain internal diagnostic evidence.

The five user-facing ZIP members are `recipe.json`, the original procedural
`original.png`, the fixed `expected.png` pixel oracle, `LICENSE.txt` and
`README.txt`. There is no catalog, journal, lock, raw report or CI/user path in
that payload. Reading and materializing it does not require the producer's
checkout, original library, fixtures or license file. It still requires the
supported loader/runtime to reconstruct a state.

## Source limitation and chosen scope

The fixed official release is LightCraft v0.14.0, source
`03c88c166c054c009db2a47187d59991f6232b85`, with the existing hash-pinned CLI and
component/license receipts. Its official `photo.relink` command converts its
argument with `std::path::absolute` before storing `Source::File.path`.
`Media::origin_ref` passes that string unchanged to a file loader, whose
filesystem hooks call `std::fs::read(path)` directly. There is no library-root
join in that load chain. A manually inserted relative catalog path would thus
depend on the native process cwd, and is not an arbitrary-cwd native-library
portability solution. No SQL/JSON catalog path is rewritten by this case.

See the pinned [official relink implementation](https://github.com/storytold/lightcraft/blob/03c88c166c054c009db2a47187d59991f6232b85/crates/engine/src/cmd/missing.rs),
[media source mapping](https://github.com/storytold/lightcraft/blob/03c88c166c054c009db2a47187d59991f6232b85/crates/engine/src/media.rs),
and [filesystem loader](https://github.com/storytold/lightcraft/blob/03c88c166c054c009db2a47187d59991f6232b85/crates/engine/src/files.rs).

This sample reuses the exact original 128x96 RGB PNG and complete 27-field
current development state retained from independent source `e4141ad2`.
Canonical full-settings SHA256 is
`deb9c4894c73b88016920e2aee39b9108ed56152e6d740c37778256a9e784417`.
The recipe contains every parameter; the existing adapter can apply only the
reviewed exposure control. Therefore a fresh native state, after explicit
zero-exposure establishment, must equal the entire recipe except exposure.
Any other field drift fails before applying the recipe edit. The resulting
complete state must equal the recipe before and after fresh native reopening.
This proves this bounded state, not arbitrary presets, crop/masks, AI, RAW or
other controls.

The case uses the existing standalone direct Core service and official SDK
stdio child. It makes no Gateway registration or routing request. The existing
`gateway_port=0` skips registration; it is not a Gateway safety-policy fix or a
managed no-election contract. No shared Runtime or Gateway source is changed.
The public managed `instance_id` is therefore nullable and is not used as a
standalone service identity. The case retains both stopped Python service
objects until comparison, records their process-local object identities and
independent owned registry directories, and verifies each actual listener's
initialization and closure. Both Core services run sequentially in one case
process; they are not two Gateway registrations or two Core processes.

## Independent native acceptance

The separate opt-in workflow runs only this case on the exact new commit.
It does not repeat the old six-job qualification as new portability evidence.

1. Build and validate the five-member payload. Bind source/oracle bytes, full
   state, scope flags and runtime. Reject duplicate keys/members, paths, links,
   unknown data, altered parameters, comments and noncanonical types.
2. Materialize the payload in fresh root B. Through existing public Core tools,
   import its own PNG into a new owned library, establish the full default-state
   guard, apply exposure 0.5, read all settings and export.
3. Use the existing owned-library close/fresh-process reopen operation. Read all
   parameters and export again. Keep raw returns/errors before assertions and
   retain PID/parent/birth/executable/lock proofs from the existing adapter.
4. Close B completely. Reversibly rename only this new case's B tree to an owned
   sibling quarantine. Its original absolute paths must remain unavailable
   through C's final SDK shutdown. The old e414 evidence is never touched.
5. Reconstruct independently in new root C from the same clean payload, create
   another new library and repeat the fresh-native reopen. Require four distinct
   owned native births, different roots/libraries and separately constructed
   in-process standalone Core services, identical full
   settings and every decoded RGB/opaque-alpha pixel. The fixed PNG bytes also
   must match the oracle. The original exposure-response thresholds remain in
   force; they are not widened to pass.
6. Restore B only to its still-empty original path and require every retained
   file hash unchanged. A cleanup/restore error stays distinct from the primary
   error. No uncertain edit is retried.

Native execution is confined to root-controlled Linux CI. Local admission and
filesystem tests do not qualify official engine behavior. The report initially
and permanently states `native_library_portability_qualified=false`; only its
recipe reconstruction result may become true. GUI, Lightroom, ICC/OCIO,
downstream consumers and full desktop installation remain unqualified. The
procedural source/recipe uses the adapter's MIT license; runtime components,
fonts, optional models and ArtCraft marks retain their separate terms.

The clean ZIP is the intended source/recipe deliverable. The workflow artifact
also holds internal diagnostic roots/raw receipts; that entire artifact must not
be advertised as a portable native library or a path-free public showcase.
