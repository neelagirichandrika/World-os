# world-loader

Validates an uploaded binary glTF (GLB) and extracts one object per mesh node with its world-space
bounding box. Every input is treated as hostile.

- `extract_in_subprocess(data)` is what the API calls. It starts `python -m worldos_loader.worker`
  with a time limit, a scrubbed environment (no `WORLDOS_*`, `AWS_*` or credential-looking
  variables) and, on POSIX, an address-space limit. A crash, hang or oversize result raises
  `WorkerFailure`; a bad file raises `InvalidAsset` with a stable `code`.
- `extract_nodes(data, limits)` is the parser. It reads only the GLB header and JSON chunk, never
  the binary buffers or images. It checks magic bytes, version and every declared length before
  allocating, caps JSON size, node count, tree depth and result count, and rejects any `uri`.
  Bounds come from the POSITION accessor `min`/`max` and the composed node transforms; a mesh
  without bounds is reported with no box (unknown), never at the origin.
- Entity types are guessed from node names with a fixed keyword list and flagged `type_guessed`;
  the API stores them with confidence 0.6. Everything else is `unknown`.

Not implemented: `.gltf` (JSON with external files), Draco/meshopt, splats, thumbnails, a separate
worker process or job queue (the child process is started by the API request), a memory limit on
Windows. See `docs/SECURITY.md` section 0 and `docs/API.md` ("GLB import").
