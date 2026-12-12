# 0004 — cap the encoded-frame backlog

## What

The FFMPEG decode thread flushes its encoded-frame queue and waits for a keyframe when the queue
is older than half of `maxFps` frames:

```c
queue_size = queue.size();
if (queue_size > maxFps / 2) {   // 0x10016531c: CMP W8, W9, ASR#1
    queue.clear();
    waitForKeyframe = true;
}
```

The threshold field is the stream's advertised frame-rate cap (`this+0x130`), not the answer to
"how much latency is acceptable". The server advertises **120 fps** while actually delivering
~60 fps, so the reset point is ~60 frames — about **one second** of backlog. The log matches:
queues reach 33, 42, 51 without being reset, which is why lag builds and then stays until
something forces a keyframe (e.g. alt-tab).

The patch changes `ASR #1` → `ASR #2`, i.e. flush at `maxFps / 4` (~30 frames, ~0.5 s at 60 fps).

## Why

This is a latency cap, not a throughput fix. It bounds the damage of a loss/jitter burst to half
of what it is now, and makes the client self-heal at ~0.5 s instead of ~1 s. It does nothing to a
healthy stream (queue is normally 0).

Trade-off: during sustained loss this triggers the flush + keyframe reset earlier and more often.
Pair it with `0002-keyframe-request-throttle` so the reset does not turn into a request storm.

If 0.5 s still feels too long, the same instruction can be changed to `ASR #3` (`1f0d896b`) for
`maxFps / 8` (~0.25 s at 60 fps).

## Risk

Low–medium. Same code path as before, just an earlier trigger point. Watch for keyframe
"pumping" (repeated `Frames buffer size` followed by `first key frame arrived`) during heavy loss.
