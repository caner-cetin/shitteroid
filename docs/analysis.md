# Boosteroid macOS client: why it lags until you alt-tab

Target: Boosteroid 1.10.24 (`com.boosteroid.macclient`), arm64, built with Qt 5.15 and an
embedded FFmpeg. The C++ symbols are not stripped, so IDA shows real function names.

## Symptom

The network is fine, but the stream sometimes gets more and more delayed (input lag) and stays
that way. Alt-tabbing away and back fixes it.

## What the log says

`~/Library/Application Support/Boosteroid Games S.R.L./bstr_client.log`

```
[RS Decoder]: Frames buffer size is about threshold: (6, 7, 8, 7)
```

`RS::Decoder::decodePacket` logs this once per second when the **encoded-packet queue** is 6 or
more deep at the moment a frame is added. At 60 fps, 6–9 queued frames is **100–150 ms** of extra
latency on the client side. One sample log had 122 of these bursts.

The log also has thousands of `Request keyframe` lines. Those are a separate issue: they line up
with real packet loss (the worst burst had 50–70 % audio packet loss at the same time), so they
are network drops, not a client bug.

> The log also stores a Google `id_token` in plaintext. Don't share it unedited.

## The pipeline

```
UDP → RS::Decoder (FEC/reassembly) → packet queue → FFMPEG decode thread
    → FFMPEG::Decoder::decodePacket → FBOContext (2 texture slots, left/right)
    → GL::BaseRenderer::paint   (runs on QQuickWindow::beforeRendering, GUI thread)
```

### 1. The decode thread (`FFMPEG::Decoder::start` lambda, `0x100165104`)

```c
lock(queue.mutex);
wait until queue.size() > 0;
n = queue.size();
if (n > threshold / 2) { queue.clear(); waitForKeyframe = true; }   // flush + keyframe request
else                   decode(queue.pop());                        // queue mutex still held
```

### 2. The decoder waits for the renderer (`decodePacket` `0x10015f7cc`, `waitRender` `0x10015ecc0`)

```c
if (refreshRate >= 58.0) {
    tries = max(1, 1000 / maxFps);                  // about 16
    while (!renderer->hasPainted(side) && --tries)
        std::this_thread::sleep_for(1ms);
}
```

Then `_sendDecodedFrame` (`0x10016074c`): if the renderer **still** hasn't painted, the
**new** frame is thrown away and the old one stays on screen. Otherwise it fills the free slot
(`YUVPtr::assign`, plus `av_frame_free` of that slot's previous frame), switches slots under
`lockLatency`, and flips `side`.

The only catch-up: while the packet queue holds more than 2, every other decoded frame is dropped
without waiting (static flags `byte_10C34BDC9` / `_MergedGlobals_114`). That drains at
2 packets per paint.

> Don't just remove the wait. The `hasPainted` check is the only thing that stops the decoder
> from freeing a VideoToolbox frame the renderer may still be drawing from (use-after-free).

### 3. What drives painting (`GLUnderItem::_reinitRenderer` `0x1001b251c`, slot `$_1` `0x1001b3064`)

```c
connect(window, &QQuickWindow::beforeRendering, [=]{
    updateViewport();
    renderer->paint();
    window->resetOpenGLState();
    window->update();          // immediately ask for the next frame
});
```

### 4. Global GL/Qt setup (`Platform::Mac::OpenGLChecker::_setDefaultFormat` `0x100196a44`)

```c
qputenv("QSG_RENDER_LOOP", "basic");   // all Qt Quick rendering happens on the GUI thread
fmt.setVersion(3, 2); fmt.setProfile(Core);
fmt.setSwapBehavior(DoubleBuffer);
fmt.setSwapInterval(1);                // swapBuffers blocks until the next screen refresh
```

## Root cause (hypothesis)

Frames are paced by two things at once: Qt's `requestUpdate` (driven by CVDisplayLink on macOS)
and a swap that blocks until the next refresh. If a frame finishes just after a refresh, it waits
for the next one, misses the next scheduled update, and renders on every other refresh:
**30 Hz on a 60 Hz panel**. A GUI-thread hiccup (QML, input events, stats overlay) is enough to
start this.

At 30 Hz paint and a 60 fps stream, the decoder can hand over 1 frame per paint plus the
every-other-frame drop: 2 packets per paint, i.e. 60 fps. **That only just keeps up with what
arrives**, so any backlog from network jitter never drains. Latency stays high until something
breaks the cycle.

Alt-tab breaks it: while the window is in the background, frames get delivered differently, the
queue passes `threshold/2`, gets flushed, a keyframe comes in, and you're back to low latency
until the next hiccup.

**Not confirmed at runtime yet.** To check: open the stats overlay while it lags and see whether
*Decoded FPS* sits near half of *Stream FPS*. Or attach lldb (the shipped app has
`get-task-allow`) and count calls to `GL::BaseRenderer::paint`.

## Fixes

| # | Change | Risk | Status |
|---|--------|------|--------|
| 0001 | `setSwapInterval(1)` → `0`: stop the swap from also waiting for refresh; Qt's update timing still paces frames | Low. Windowed GL is composited, so no tearing | Patch ready, untested in play |
| 0002 | Keyframe-request throttle `1001000` ns (1 ms, wrong unit) → 250 ms | Low | Patch ready, untested in play |
| (idea) | Render loop `basic` → `threaded`: paint stops depending on GUI-thread stalls | Medium. Their GL code may assume the GUI thread | Not done |
| (idea) | Make "newest frame wins" safe: hold `lockRendering` around `assign`/`av_frame_free` and drop the `hasPainted` wait | High. Needs code injection, not a byte patch | Not done |

## Useful symbols (1.10.24)

| Address | Symbol |
|---|---|
| `0x100165104` | `FFMPEG::Decoder::start` decode-thread lambda |
| `0x10015f7cc` | `FFMPEG::Decoder::decodePacket(void const*, unsigned)` |
| `0x10015ecc0` | `FFMPEG::Decoder::waitRender()` |
| `0x10016074c` | `FFMPEG::Decoder::_sendDecodedFrame(AVFrame*)` |
| `0x10015b7e4`* | `RS::Decoder::decodePacket` (threshold log) |
| `0x1001562f8` | `Core::Video::GLRender::paint()` |
| `0x1001b251c` | `Core::UI::GLUnderItem::_reinitRenderer()` |
| `0x1001b3064` | `_reinitRenderer()::$_1` (the beforeRendering slot) |
| `0x100154c08` | `FBOContext::hasPainted(bool)`: reads flag at `this+288/289` |
| `0x100196a44` | `Platform::Mac::OpenGLChecker::_setDefaultFormat()` |
| `0x1062c3a08` | `vtable for FBOContext` (IStreamRenderer part starts at `+0x170`) |

\* Address of the cross-reference inside the function, not the function start.

`IStreamRenderer` vtable slots, as the decoder calls them: `+0x18` setTextures, `+0x20` hasPainted,
`+0x40/+0x48` switchTextureToLeft/Right, `+0x50/+0x58` setTimestamp*, `+0x60/+0x68`
setFrameNo*, `+0x78` incEncoded, `+0x88/+0x90` lock/unlockWorking, `+0x98/+0xa0`
lock/unlockRendering, `+0xa8/+0xb0` lock/unlockLatency.
