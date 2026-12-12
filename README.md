# shitteroid

Reproducible binary patches for the Boosteroid macOS client, plus notes on what's wrong with it.

## Usage

```sh
./shitteroid.py list                 # available patches
./shitteroid.py status               # check /Applications/Boosteroid.app
./shitteroid.py apply                # → ~/Applications/Boosteroid (shitteroid).app
./shitteroid.py apply 0001-swap-interval-0 --dst "/some/where/Boosteroid.app"
./shitteroid.py apply --any-version  # new client version: find patch sites by byte signature
```

`apply` **never modifies the source app**. It:

1. copies it with `ditto`
2. finds each edit: uses the fixed offset if the binary's SHA-256 matches the one the patch was
   written for, otherwise searches for the byte signature (must match exactly once)
3. checks the expected original bytes are there and refuses to write if they aren't
4. re-signs the copy ad-hoc, keeping the original entitlements (microphone access, etc.)
5. removes the quarantine flag

Running `apply` again is safe: edits that are already applied are skipped.

After patching, expect to log in again and re-grant microphone access, since the signature
changed. The built-in updater will replace a patched copy with an unpatched one, so re-run `apply`
after updates.

## Patches

| ID | Version | What | Doc |
|----|---------|------|-----|
| `0001-swap-interval-0` | 1.10.24 | Swap no longer waits for refresh, so the decoder → renderer path stops building up lag | [docs](docs/0001-swap-interval-0.md) |
| `0002-keyframe-request-throttle` | 1.10.24 | Keyframe requests were only throttled to 1.001 ms (wrong unit) → 250 ms, so loss bursts don't turn into request floods | [docs](docs/0002-keyframe-request-throttle.md) |
| `0004-lower-queue-reset` | 1.10.24 | Reset the encoded-frame backlog at `maxFps/4` instead of `/2`, capping loss-induced lag at ~0.5 s instead of ~1 s | [docs](docs/0004-lower-queue-reset.md) |
| `0005-shorter-render-wait` | 1.10.24 | Halve the decoder's render handshake wait (8–16 ms → 4–8 ms) | [docs](docs/0005-shorter-render-wait.md) |
| `0006-enable-game-mode` | 1.10.24 | Add `LSSupportsGameMode` / `GCSupportsGameMode` to Info.plist so macOS Game Mode actually engages | [docs](docs/0006-enable-game-mode.md) |

## Layout

```
patches/<app version>/<id>.json   patch definitions (offset, before/after bytes, signature)
docs/analysis.md                  reverse-engineering notes: pipeline, root cause, symbol table
docs/<id>.md                      per-patch reasoning
tools/                            RE helpers (see below)
shitteroid.py                     patcher
```

### Patch format

```jsonc
{
  "id": "0001-swap-interval-0",
  "target": { "app_version": "1.10.24", "binary": "Contents/MacOS/Boosteroid", "sha256": "…" },
  "edits": [{
    "va": "0x100196ae0", "file_offset": "0x196ae0",
    "before": "21008052", "after": "01008052",
    "signature": "e0230091 41008052 ???????? …",   // ?? = any byte
    "signature_patch_offset": 16                       // where in the signature the edit is
  }]
}
```

## Tools

- `tools/ida`: call the **old-style** ida-pro-mcp IDA plugin (JSON-RPC on `localhost:13337`).
  `tools/ida decompile_function '{"address":"0x10015ecc0"}'`
- `tools/straddr.py BINARY "needle" …`: virtual address of C strings (handy before IDA has
  finished building its string list)
- `tools/vtbl.py BINARY VTABLE_VA N`: dump N vtable entries with symbol names (handles chained
  fixups)

Run Python helpers with `python3 -I`.
