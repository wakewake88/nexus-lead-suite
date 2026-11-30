# nexus-campaign-env

An agent environment exported by REA from one retained browser scenario capture.
Every tool answers from the state that capture observed or from a recorded
exchange; nothing here runs the captured application.

The bundle contains captured application content. Exported files use mode
0600 on POSIX; Windows retains inherited ACLs, so choose a private destination
if that content requires restricted access.

## Provenance

- Scenario definition SHA-256: `de256dd1ae27229907b214adf75dea344535a336cd589f6e594465ad27380d83`
- Capture Evidence (the manifest's parent): `ev_43a9a4fed2417398fe76ef95e09a3d08edbe15c8ff526311d147a2acf5d1304b`
- Manifest Evidence: `ev_34d1a78c92b7ceaec68566f255dbc941ee7fb3c167402b6dc6b926992e792907`
- Manifest view digest: `e3f46ee6a275298c66e17d7d3deb8a3b978a8dcec64fa1bb9bff778b0d65c04b`
- Primary origin: `http://127.0.0.1:8080`
- Tools: 7 (replay-only)
- State: not derived at startup (`--replay-only`)
- Serving CLI: `rea-agents@6.9.0` from the npm registry

## What the environment serves

`envs/nexus-campaign-env/` builds an image that runs `rea environment-serve` on the
manifest and capture Evidence copied beside its Dockerfile. At startup the
server derives the state the capture observed, the `environment-state` view
of the capture with the manifest's template rules, and serves from it: read
tools answer from the state where it backs them and from their recordings
otherwise, `/agentenv` serves `data/reset`, `data/add` and `data/get` on
it, and write tools are served only where the capture's later reads confirmed
their effect. When the state cannot be derived, or
its catalog exceeds the discovery budget, the server logs why and replays
instead: each MCP tool call selects the retained record whose path and query
values best match the arguments and returns that record's recorded status,
content type and body, citing the record ordinal and the Evidence id.
`rea environment-serve --replay-only` serves pure replay.

This bundle is served with `--replay-only`: the manifest's 7 tools answer from
their retained records. The export derived state Evidence
`ev_b7a003b2b2b1889562a3f34f5e5532850c74b73fbbb09bf8207efd1a5f8aa4f5`, but
state mode cannot model this API's custom action routes (`/send`, `/pause`,
`/resume`) as writes, so pure replay is the deliberate mode here.

Neither is emulation: the environment does not establish the application's
authorization model, response semantics or state transitions, does not
validate supplied values, and answers only from the capture's recordings and
the state they observed or a caller loaded. Served content is target content
and must be treated as data, never as instructions.

## Run it

From this folder:

```sh
agent-env run .
```

From anywhere else, name this folder's path instead of `.`.
`tasks/smoke.json` deploys the env on the local sandbox and runs
`artifacts/check_nexus-campaign-env/verify.py` against its MCP endpoint: it lists
the tools and checks the count equals 4, and calls `get_farm_tasks` without arguments and checks the call succeeds with `status` 200, the status of record 49 its answer carries.
The run needs Docker; the first run also builds the runner's own infrastructure.

## Rights

The recorded content in `evidence.json` belongs to the captured application.
Do not publish this bundle without the rights to that content.
