# 0006 — enable macOS Game Mode

## What

The client already declares itself a game:

```
LSApplicationCategoryType = public.app-category.games
```

but on current macOS that is not enough to opt into Game Mode. Apple's opt-in requires two more
Info.plist keys:

```
LSSupportsGameMode  = true     (macOS 26+)
GCSupportsGameMode  = true     (GameController)
```

Neither is present in Boosteroid 1.10.24, so `gamepolicyd` never considers it a game and Game Mode
never turns on. GeForce NOW ships these keys, which is why it gets Game Mode and Boosteroid does
not.

This patch only edits the copied app's `Contents/Info.plist` before the ad-hoc re-sign. No bytes in
the executable change.

## Why it matters

Game Mode gives the foreground game higher CPU/GPU scheduling priority, reduces background
activity, raises controller polling, and on macOS 26 also shortens Bluetooth audio latency
(~160 ms → ~80 ms). This is the OS-level prioritisation the client is missing.

## Verify

Launch the patched copy and check the policy daemon:

```sh
log show --last 2m --predicate 'process == "gamepolicyd"' --style compact | grep -i boosteroid
```

Expected: a line like

```
Found game GameProcess("Boosteroid" ... labelReason=LSSupportsGameMode (Info.plist))
Game mode enabled ... status is now on
```

Game Mode turns on at launch on macOS 26+, before a stream is even connected.

## Caveats

- Game Mode is a system-wide mode. Some setups report audio glitches (Bluetooth time-stretch) and
  sluggish synthetic mouse movement while it is on; both are known OS side effects, not client
  bugs. It can be turned off per-app without removing this patch: `Cmd+Esc` → Settings → Game
  Mode → off. The choice persists across launches.
- If the client later ships the keys itself, this patch becomes a no-op.

## Risk

Low. It is metadata only and is applied to the copy before signing. Deleting the copy removes it
entirely.
