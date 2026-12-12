# 0003 — threaded render loop (REJECTED)

This patch was written and tested, and it **does not work**. It is documented here so it does not
get re-attempted.

## What it tried

`Platform::Mac::OpenGLChecker::_setDefaultFormat` (`0x100196a44`) hard-codes:

```c
qputenv("QSG_RENDER_LOOP", "basic");
```

The patch retargeted the `ADRL X1, aBasic` pair at `0x100196a54` from the `"basic"` literal
(`0x10606812f`) to the existing `"threaded"` literal (`0x1060af0fd`), so Qt would use its threaded
render loop and paint video on the render thread instead of the GUI thread.

Bytes: `81 f6 02 d0 21 bc 04 91` → `c1 f8 02 b0 21 f4 03 91`.

## Result

The client exits immediately on startup (exit code 6). Running under lldb:

```
Process stopped
* thread #33, name = 'QSGRenderThread', stop reason = EXC_BREAKPOINT
    frame #0: AppKit`-[NSOpenGLContext setView:] + 212
```

AppKit raises when Qt's render thread attaches its `NSOpenGLContext` to the window's view. The
app's renderer/GL setup cannot run on Qt's threaded loop. Not fixable with a constant change.

## What to do instead

- `0001` + `0002` are safe and run.
- For the freeze/alt-tab behaviour, the remaining approach is a small injected library
  (paint watchdog: if `hasPainted` has not flipped for >100 ms, force a repaint / release the
  cursor clip and input tap). That cannot be done as a byte patch.
