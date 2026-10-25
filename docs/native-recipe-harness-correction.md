# Standalone service identity correction

The first recipe run on adapter commit
`71d3a1895241b2cabf3a9172d4f463db5873f829` failed in its final harness
assertion, after both native reconstructions had completed. Run
`40237416151` retained the original raw report and logs in artifact
`12615702169` (`lightcraft-state-recipe-proof`, 108139 bytes, archive SHA256
`ca6193456e37347179606b12865bee072791f41a30e35a3132530675d7277d46`).

The failed assertion required distinct public `server.instance_id` values.
Both values were JSON `null`: this is the existing direct standalone mode
without Gateway registration. Requiring distinct managed registration IDs was
incorrect for this file-reconstruction contract. The failure remains retained;
it is not counted as a passing qualification.

The corrected harness keeps these actual nullable values. It observes each
separately constructed and stopped Python service object, its initialized
listener and its own registry directory. Object identity is explicitly local
to the case process, retained without reuse until comparison. It is not an
official Runtime identity, managed Core/project/readiness proof, registration
or routing qualification. Both direct Core services run sequentially in the
same Python process; no registration is attempted or configuration changed.

The required file/native proof retains four distinct actual native PID/birth
pairs, own-parent/executable receipts, different owned library paths and
filesystem identities, phase-to-library metadata binding, old B paths absent
through C shutdown, unchanged B restoration, all 27 settings, every decoded
pixel, fixed PNG bytes and the original exposure-response oracle. No vendor
operation is replayed after an uncertain result and no production SDK/action,
Gateway endpoint or security policy is changed. New-head native CI must pass
before the reconstruction result is qualified.
