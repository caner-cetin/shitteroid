#!/usr/bin/env -S python3 -I
"""Reproducibly patch the Boosteroid macOS client.

    ./shitteroid.py list
    ./shitteroid.py status [--app PATH]
    ./shitteroid.py apply  [--src PATH] [--dst PATH] [--any-version] [PATCH_ID ...]

`apply` never touches the source app: it copies it, patches the copy,
and re-signs the copy ad-hoc with the source app's entitlements.
"""
import argparse
import hashlib
import json
import plistlib
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PATCHES = ROOT / "patches"
DEFAULT_SRC = Path("/Applications/Boosteroid.app")
DEFAULT_DST = Path.home() / "Applications" / "Boosteroid (shitteroid).app"


def app_version(app: Path) -> str:
    with open(app / "Contents" / "Info.plist", "rb") as f:
        return plistlib.load(f)["CFBundleShortVersionString"]


def load_patches(version: str | None):
    dirs = [PATCHES / version] if version else sorted(p for p in PATCHES.iterdir() if p.is_dir())
    for d in dirs:
        for f in sorted(d.glob("*.json")):
            yield json.loads(f.read_text())


def parse_sig(sig: str):
    toks = "".join(sig.split())
    return [None if toks[i:i + 2] == "??" else int(toks[i:i + 2], 16) for i in range(0, len(toks), 2)]


def find_sig(data: bytes, sig):
    # anchor on the longest run of fixed bytes, then verify the whole pattern
    runs, cur = [], []
    for i, b in enumerate(sig):
        if b is None:
            cur = []
        else:
            if not cur:
                runs.append(cur)
            cur.append((i, b))
    anchor = max(runs, key=len)
    a_off, a_bytes = anchor[0][0], bytes(b for _, b in anchor)
    hits, pos = [], data.find(a_bytes)
    while pos != -1:
        start = pos - a_off
        if start >= 0 and all(b is None or data[start + i] == b for i, b in enumerate(sig)):
            hits.append(start)
        pos = data.find(a_bytes, pos + 1)
    return hits


def locate(edit, data: bytes, pristine: bool):
    """Return (offset, how) for an edit, or raise."""
    if pristine:
        return int(edit["file_offset"], 16), "offset"
    sig, rel = parse_sig(edit["signature"]), edit["signature_patch_offset"]
    hits = find_sig(data, sig)
    if not hits:  # maybe already patched: retry with the patched bytes spliced into the signature
        after = bytes.fromhex(edit["after"])
        hits = find_sig(data, sig[:rel] + list(after) + sig[rel + len(after):])
    if len(hits) != 1:
        raise RuntimeError(f"signature matched {len(hits)} times (need exactly 1)")
    return hits[0] + rel, "signature"


def edit_state(edit, data: bytes, pristine: bool):
    off, how = locate(edit, data, pristine)
    before, after = bytes.fromhex(edit["before"]), bytes.fromhex(edit["after"])
    cur = data[off:off + len(before)]
    state = "applied" if cur == after else "unpatched" if cur == before else f"unexpected bytes {cur.hex()}"
    return off, how, state, before, after


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def cmd_list(_):
    for p in load_patches(None):
        print(f"{p['target']['app_version']:>8}  {p['id']:<28} {p['title']}")


def cmd_status(args):
    app = Path(args.app)
    ver = app_version(app)
    binary = app / "Contents" / "MacOS" / "Boosteroid"
    data = binary.read_bytes()
    digest = sha256(binary)
    print(f"{app}  version {ver}  sha256 {digest}")
    info = app / "Contents" / "Info.plist"
    pl = plistlib.load(open(info, "rb")) if info.exists() else {}
    for p in load_patches(None if args.any_version else ver):
        pristine = digest == p["target"]["sha256"]
        for e in p["edits"]:
            try:
                off, how, state, *_ = edit_state(e, data, pristine)
                print(f"  {p['id']:<28} {hex(off)} ({how}): {state}")
            except RuntimeError as ex:
                print(f"  {p['id']:<28} cannot locate: {ex}")
        for key, want in (p.get("plist") or {}).items():
            have = pl.get(key)
            state = "applied" if have == want else f"unpatched (present: {have!r})"
            print(f"  {p['id']:<28} Info.plist {key}: {state}")


def cmd_apply(args):
    src, dst = Path(args.src), Path(args.dst)
    if src.resolve() == dst.resolve():
        sys.exit("refusing to patch the source app in place; pick a different --dst")
    ver = app_version(src)
    patches = list(load_patches(None if args.any_version else ver))
    if args.ids:
        patches = [p for p in patches if p["id"] in args.ids]
        missing = set(args.ids) - {p["id"] for p in patches}
        if missing:
            sys.exit(f"unknown patch id(s) for {ver}: {', '.join(sorted(missing))}")
    if not patches:
        sys.exit(f"no patches for Boosteroid {ver} (try --any-version to use byte signatures)")

    src_bin = src / "Contents" / "MacOS" / "Boosteroid"
    data = bytearray(src_bin.read_bytes())
    digest = sha256(src_bin)
    print(f"source: {src} ({ver}, sha256 {digest[:16]}…)")

    for p in patches:
        pristine = digest == p["target"]["sha256"]
        for e in p["edits"]:
            off, how, state, before, after = edit_state(e, bytes(data), pristine)
            if state.startswith("unexpected"):
                sys.exit(f"{p['id']}: {state} at {hex(off)}; aborting, nothing written")
            if state == "unpatched":
                data[off:off + len(after)] = after
            print(f"  {p['id']:<28} {hex(off)} via {how}: {e['asm_before']} -> {e['asm_after']}"
                  + (" (already applied)" if state == "applied" else ""))

    if dst.exists():
        shutil.rmtree(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ditto", str(src), str(dst)], check=True)
    (dst / "Contents" / "MacOS" / "Boosteroid").write_bytes(bytes(data))

    plist_updates = {}
    for p in patches:
        plist_updates.update(p.get("plist") or {})
    if plist_updates:
        info = dst / "Contents" / "Info.plist"
        raw = info.read_bytes()
        fmt = plistlib.FMT_BINARY if raw.startswith(b"bplist00") else plistlib.FMT_XML
        pl = plistlib.loads(raw)
        for key, value in plist_updates.items():
            pl[key] = value
            print(f"  {'(Info.plist)':<28} {key} = {value!r}")
        info.write_bytes(plistlib.dumps(pl, fmt=fmt))

    with tempfile.NamedTemporaryFile(suffix=".plist", delete=False) as ent:
        r = subprocess.run(["codesign", "-d", "--entitlements", ":-", str(src)], capture_output=True)
        ent.write(r.stdout)
    sign = ["codesign", "--force", "--deep", "--sign", "-", "--options", "runtime"]
    if r.stdout.strip():
        sign += ["--entitlements", ent.name]
    subprocess.run(sign + [str(dst)], check=True, capture_output=True)
    subprocess.run(["codesign", "--verify", "--deep", "--strict", str(dst)], check=True)
    subprocess.run(["xattr", "-dr", "com.apple.quarantine", str(dst)], capture_output=True)
    Path(ent.name).unlink(missing_ok=True)
    print(f"patched copy: {dst}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list").set_defaults(fn=cmd_list)
    s = sub.add_parser("status")
    s.add_argument("--app", default=str(DEFAULT_SRC))
    s.add_argument("--any-version", action="store_true")
    s.set_defaults(fn=cmd_status)
    a = sub.add_parser("apply")
    a.add_argument("--src", default=str(DEFAULT_SRC))
    a.add_argument("--dst", default=str(DEFAULT_DST))
    a.add_argument("--any-version", action="store_true",
                   help="try every patch, locating edits by byte signature")
    a.add_argument("ids", nargs="*", help="patch ids (default: all for the detected version)")
    a.set_defaults(fn=cmd_apply)
    args = ap.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
