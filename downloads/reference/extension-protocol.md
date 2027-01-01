# Extension Protocol & SDKs (v2)

See [rules/extensions.md](rules/extensions.md) for the v2 architecture overview.

## Host Bridge (HTTP + WebSocket)

Bound on `127.0.0.1:0` with a per-session bearer token written to `~/.hanafubuki/dev-bridge.json` and injected into supervised backends as `HANAFUBUKI_HOST_URL` / `HANAFUBUKI_HOST_TOKEN`:

- `GET /v1/health`
- `POST /v1/call` — `{ extensionId, method, payload }`
  - `host.info`, `host.settings.get`
  - `extensions.list`, `extensions.settings.get`, `extensions.settings.patch`, `extensions.call_dylib`
  - `instances.list`, `instances.types`, `instances.register_type`, `instances.unregister_type`
  - `mcp.register_tool`, `mcp.unregister_tool`, `mcp.list_tools`
  - `events.emit`
  - `fs.read`, `fs.write`, `fs.exists`, `fs.mkdir`, `fs.remove`, `fs.list`
  - `tauri.invoke` (escape hatch)
- `GET /v1/events` — WebSocket live event stream (subscribe & publish)
- `POST /v1/dev/attach` / `POST /v1/dev/detach` — `hf-ext dev` Shadow Override handshake

## Native Dynamic Library C ABI v1

Implemented by `hanafubuki-extension-sdk` (`export_native_extension!`) and loaded by `hanafubuki-extensions::LoadedDylib`:

- `hanafubuki_extension_abi_version() -> u32` (`1`)
- `hanafubuki_extension_init(host: *const NativeHostVTable) -> *mut c_void`
- `hanafubuki_extension_call(handle, method_ptr, method_len, payload_ptr, payload_len, out_buf) -> i32`
- `hanafubuki_extension_shutdown(handle)`
- `hanafubuki_extension_free_buf(buf: NativeBuffer)`

## SDK Packages

- TypeScript SDK + CLI: `packages/extension-sdk` (`@hanafubuki/extension-sdk`, `hf-ext`)
- Scaffold CLI: `packages/create-extension` (`@hanafubuki/create-extension`)
- Python SDK: `sdk/python` (`hanafubuki-sdk`)
- Rust SDK: `src-tauri/crates/hanafubuki-extension-sdk` (`hanafubuki-extension-sdk`)
- Examples: `examples/extensions/` (`hello-frontend`, `python-fullstack`, `desktop-pet`, `native-dylib`)
