# Loopback development host

Status: development bridge, **not a packaged desktop application**. Python 3
standard library only. Serves the UI and forwards a restricted command set to
one owned Rust process. No ASR, models, uploads, telemetry or production settings.

From the repository root:

```sh
cargo build --offline --locked --manifest-path portable/bridge/Cargo.toml
python3 portable/host/server.py --bridge portable/bridge/target/debug/tihulu-playback-bridge
```

Optional explicit media (development only, no uploads):

```sh
python3 portable/host/server.py --bridge ... --media /explicit/regular/file.wav
```

Only one explicitly selected regular file is served, under an opaque
`/media/<token>` handle with the fixed reserved media id
`18446744073709551615`. URLs, stdin, devices and directories are rejected
before opening (short code, no raw path). The descriptor is `/api/media`
(custom header required); video requests are authorized by exact loopback
Host, the unguessable token and origin policy only, never a custom header.
Single byte ranges only (no multipart), 64 KiB bounded streaming from a
retained read-only descriptor; CORP `same-origin` on all media responses; no
CORS. A large full-file stream still occupies the single-threaded host.

On Windows use `python` and the `.exe` executable suffix. Open the printed
`http://127.0.0.1:PORT` address. The host binds only IPv4 loopback, with an
ephemeral port by default. Stop with Ctrl+C; it terminates only its own worker.
It never launches the installed Media Center or imports existing settings.

The browser still decodes selected media locally; filenames and file bytes
are not sent to the host. This stage connects player state to real Rust logic,
not inference. Standalone static hosting remains a browser-only fallback.

## Tests

```sh
python3 -m unittest discover -s portable/host -p 'test_*.py' -v
```

HTTP/security tests use synthetic loopback requests. Worker lifecycle tests use
an owned synthetic Python subprocess; they do not prove the real Rust binary
protocol. End-to-end acceptance with the built Rust binary is a separate gate.

After building the real bridge, tests in `test_rust_integration.py` exercise
the actual HTTP -> host -> Rust -> core path. Set `TIHULU_REQUIRE_BRIDGE=1`
to fail rather than skip if that executable is missing (required in CI).

Optional narrow timing baseline:

```sh
python3 portable/host/measure_bridge.py --bridge portable/bridge/target/debug/tihulu-playback-bridge
```

This measures only owned-process startup and synthetic stdio round trips.
It is not an application startup/seek/ASR benchmark or an old-version comparison.

## Boundary controls and limits

- Exact loopback Host validation; no CORS; custom client header and exact Origin
  required for POST. GET state requires the custom header. No authentication
  guarantee against another process already running as the same OS user.
- Numeric loopback binding bypasses `HTTPServer`'s reverse-DNS lookup; startup
  must not wait for a hostname resolver. Non-loopback bind addresses are rejected.
- Static asset allowlist; no directory listings, arbitrary file paths, uploads,
  external command execution, model management or ASR-enable API.
- HTTP body <=2048 bytes, bridge output <=8192 bytes, serialized requests and
  two-second worker response deadline. Failure permanently closes that worker
  to prevent late-response/request miscorrelation.
- Token strings preserve 64-bit IDs. Numeric commands are range/arity checked.
- Single-request HTTP server deliberately limits concurrency; not production
  hosting. No TLS; do not proxy or expose it beyond loopback.
- No request-body/path logging. This is not a general security certification.
- The executable supplied with `--bridge` is trusted code selected by the
  operator, not an untrusted upload. Do not point it at arbitrary programs.
- The CSP allows inline style changes for live Appearance but forbids remote
  assets, remote connections, embedding and plugins.
