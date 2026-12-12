# 0002: keyframe-request throttle: 1.001 ms → 250 ms

**Function:** `Core::Video::RS::Decoder::decodePacket(void const*, unsigned)`
**Edit:** VA `0x100159a48` / file offset `0x159a48` in 1.10.24

```
0x100159a40  BL    steady_clock::now
0x100159a44  LDR   X8, [X28,#0xF0]          ; time of the last keyframe request
0x100159a48  MOV   W9, #0xF4628             ; 1,001,000   →  MOV W9, #0xEE6B280 (250,000,000)
0x100159a50  SUB   X8, X0, X8
0x100159a54  CMP   X8, X9
0x100159a58  B.LT  skip                     ; too soon, don't ask again
```

## The bug

When a frame can't be rebuilt from its packets (they were lost), the decoder sends a
`Request keyframe` to the server. There's supposed to be a minimum gap between requests:

```c
if (!waitingForKeyframe || now() - lastRequest >= 1001000)   // libc++ steady_clock counts in ns
    requestKeyframe();
```

`steady_clock` counts in **nanoseconds**, so `1001000` is **1.001 ms**. It was almost certainly
meant to be 1001 ms, written in the wrong unit. In practice there's no limit at all: every broken
frame (about every 16 ms) sends another request. The log confirms it: during freezes, `Request
keyframe` lines arrive 10–20 ms apart, ~23,500 in one log, up to 2,661 in a single minute.

## Why it matters

Each keyframe is several times bigger than a normal frame. Flooding the server with requests during
a loss burst means:

1. the server may send keyframes back to back → bitrate spikes,
2. on Wi-Fi, a bigger burst → more packet loss → more broken frames → more requests.

That loop can stretch a short Wi-Fi hiccup into a multi-second freeze. (How the server handles
repeated requests isn't known, since it's server-side; this is the plausible failure mode.)

## Why 250 ms (not the probably-intended 1001 ms)

A keyframe arrives within about one round trip plus encode time (well under 250 ms). If the first
keyframe is lost too, a 1 s gap means a guaranteed 1 s freeze. 250 ms still cuts requests about
15× compared with now, while retrying quickly. Easy to change in the JSON.

## Test

Count `Request keyframe` lines per freeze in `bstr_client.log`: they should be ≥250 ms apart. Then
see whether freezes during loss bursts get shorter.

_Not yet tested in a real session._ Test it separately from 0001 so the two effects don't mix:
`./shitteroid.py apply 0002-keyframe-request-throttle`.
