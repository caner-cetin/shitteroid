# 0001: setSwapInterval(1) → 0

**Function:** `Platform::Mac::OpenGLChecker::_setDefaultFormat()`
**Edit:** VA `0x100196ae0` / file offset `0x196ae0` in 1.10.24

```
0x100196adc  ADD  X0, SP, #8
0x100196ae0  MOV  W1, #1        ; 21 00 80 52  →  MOV W1, #0  ; 01 00 80 52
0x100196ae4  BL   QSurfaceFormat::setSwapInterval(int)
```

## Why

With swap interval 1, the GL swap blocks on the GUI thread until the next screen refresh. Qt's
`requestUpdate` is already timed to refresh on macOS, so frames wait twice, and that can lock
painting at half the refresh rate. The decoder only hands over a new frame after the previous one
was painted, so slower painting means encoded packets pile up (100–150 ms of extra input lag).
Full write-up: [analysis.md](analysis.md).

With interval 0, the swap returns right away and Qt's update timing alone paces frames.

## Locating it in other versions

The JSON has a byte signature that skips over the `BL` targets:

```
e0230091 41008052 ???????? e0230091 21008052 ???????? e0230091
ADD X0,SP,#8 | MOV W1,#2 | BL setSwapBehavior | ADD X0,SP,#8 | MOV W1,#1 | BL setSwapInterval | ADD …
```

`./shitteroid.py apply --any-version` uses it when the binary's hash doesn't match.

## Side effects

- Possible tearing in true fullscreen. Windowed GL on macOS is composited, so it shouldn't tear
  there.
- Qt's update requests stay vsync-aligned, so the frame rate shouldn't run away and burn GPU.
  Not measured yet.

## Test result

_Not yet tested in a real session._ To check: in-game stats, *Decoded FPS* vs *Stream FPS*, and
whether `Frames buffer size is about threshold` still shows up in `bstr_client.log`.
