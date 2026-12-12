# 0005 — shorter render handshake wait

## What

Before handing a decoded frame to the renderer, the decode thread waits for the painter:

```c
if (refreshRate >= 58.0 && !renderer->hasPainted(side)) {
    tries = max(1, 1000 / maxFps);      // 0x10015ed08: MOV W8, #1000
    while (--tries) {
        sleep(1 ms);
        if (renderer->hasPainted(side)) break;
    }
}
```

With `maxFps = 120` this is up to 8 ms per frame; with 60 it is 16 ms. The patch halves it
(`MOV W8, #500`), capping the handshake at 4–8 ms.

## Why

When the painter is behind, the decoder blocks for the full window and still may discard the frame
afterwards. Halving the window means a decode/paint hiccup costs a few ms instead of 8–16 ms, and
the decoder starts dropping stale frames sooner instead of adding latency to the queue.

This is a small, purely latency-oriented change; in a healthy session `hasPainted` is almost always
already true, so this code path is rarely entered.

## Risk

Low. If the painter is genuinely slower than the stream, frames are discarded slightly sooner.
That is a frame drop, not a crash, and the existing "drop every other frame while backlogged"
logic already does this.

Not a fix for the render loop stopping entirely (that is the separate watchdog idea).
