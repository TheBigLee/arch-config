#!/usr/bin/env python3
"""Compare two hypr-state-dump.sh outputs.

usage: hypr-state-diff.py <baseline_dir> <current_dir> [--allow FILE]

Exit 0 when there are no unexpected differences, 1 otherwise. Each
difference is printed on one line:

  bind-removed <modmask> <key> <submap>
  bind-added   <modmask> <key> <submap>
  bind-changed <modmask> <key> <submap>: <baseline> -> <current>
  option <name>: <baseline> -> <current>
  monitor <name>: <baseline> -> <current>
  layers: <baseline> -> <current>
  file <name> differs
  allowed-but-present <allow entry>   (allow entry no longer matches a difference)

Allow file: one entry per line, `bind-removed <modmask> <key> <submap>` or
`option <name>`; `#` starts a comment.
"""
import argparse
import json
import re
import sys
from pathlib import Path

SCRIPT_PATH_RE = (re.compile(r"/\.config/hypr/UserScripts/"), "/.config/hypr/scripts/")
BIND_FLAGS = ("locked", "mouse", "release", "repeat", "longPress", "non_consuming",
              "catch_all", "allow_input_capture")
MONITOR_FIELDS = ("width", "height", "refreshRate", "x", "y", "scale", "transform",
                  "vrr", "disabled")


def load_json(d: Path, name: str):
    p = d / name
    return json.loads(p.read_text()) if p.exists() else None


def dispatcher_kind(disp: str) -> str:
    # Lua binds print as "function: 0x..." or "HL.Dispatcher(<name>)" and never
    # show their command, so both are just "lua" here; hypr-lua-diff.py compares
    # what they actually do.
    return "lua" if disp.startswith(("function:", "HL.Dispatcher(")) else disp


def normalise_arg(b: dict) -> str:
    # Lua binds expose a registration index, not the command: not comparable.
    if b["dispatcher"].startswith(("HL.Dispatcher(", "function:")):
        return ""
    pat, repl = SCRIPT_PATH_RE
    return pat.sub(repl, b.get("arg", ""))


def binds(d: Path) -> dict:
    out = {}
    for b in load_json(d, "binds.json") or []:
        key = (str(b["modmask"]), b["key"], b.get("submap", ""))
        val = (dispatcher_kind(b["dispatcher"]), normalise_arg(b), b.get("description", ""),
               tuple(b.get(f) for f in BIND_FLAGS))
        out.setdefault(key, []).append(val)
    return {k: sorted(v) for k, v in out.items()}


def monitors(d: Path) -> dict:
    return {m["name"]: {f: m.get(f) for f in MONITOR_FIELDS}
            for m in load_json(d, "monitors.json") or []}


def layers(d: Path) -> list:
    out = []
    for mon, data in (load_json(d, "layers.json") or {}).items():
        for level, entries in data.get("levels", {}).items():
            for e in entries:
                out.append((mon, level, e.get("namespace"), e.get("w"), e.get("h")))
    return sorted(out)


def unordered(x):
    # Hyprland lists animations and curves in no fixed order (it changes
    # after a restart): compare lists as sorted sets.
    if isinstance(x, list):
        return sorted((unordered(i) for i in x), key=lambda v: json.dumps(v, sort_keys=True))
    if isinstance(x, dict):
        return {k: unordered(v) for k, v in x.items()}
    return x


def diff(base: Path, cur: Path) -> list:
    lines = []
    b, c = binds(base), binds(cur)
    for k in sorted(b.keys() - c.keys()):
        lines.append("bind-removed " + " ".join(k))
    for k in sorted(c.keys() - b.keys()):
        lines.append("bind-added " + " ".join(k))
    for k in sorted(b.keys() & c.keys()):
        if b[k] != c[k]:
            lines.append(f"bind-changed {' '.join(k)}: {b[k]} -> {c[k]}")

    bo, co = load_json(base, "options.json") or {}, load_json(cur, "options.json") or {}
    for name in sorted(bo.keys() | co.keys()):
        if bo.get(name) != co.get(name):
            lines.append(f"option {name}: {bo.get(name)} -> {co.get(name)}")

    bm, cm = monitors(base), monitors(cur)
    for name in sorted(bm.keys() | cm.keys()):
        if bm.get(name) != cm.get(name):
            lines.append(f"monitor {name}: {bm.get(name)} -> {cm.get(name)}")

    bl, cl = layers(base), layers(cur)
    if bl != cl:
        lines.append(f"layers: {sorted(set(bl) - set(cl))} -> {sorted(set(cl) - set(bl))}")

    if unordered(load_json(base, "animations.json")) != unordered(load_json(cur, "animations.json")):
        lines.append("file animations.json differs")

    for name in ("workspacerules.json", "gsettings.txt", "kvantum.txt", "fonts.txt"):
        bp, cp = base / name, cur / name
        if (bp.read_bytes() if bp.exists() else None) != (cp.read_bytes() if cp.exists() else None):
            lines.append(f"file {name} differs")
    return lines


def load_allow(path: str | None) -> list:
    if not path:
        return []
    entries = []
    for raw in Path(path).read_text().splitlines():
        line = raw.split("#", 1)[0].rstrip()
        if line.strip():
            entries.append(line.strip())
    return entries


def allowed(line: str, entry: str) -> bool:
    if entry.startswith("bind-removed "):
        return line.strip() == entry
    if entry.startswith("option "):
        return line.startswith(entry + ":")
    return False


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("baseline", type=Path)
    ap.add_argument("current", type=Path)
    ap.add_argument("--allow")
    args = ap.parse_args()

    lines = diff(args.baseline, args.current)
    allow = load_allow(args.allow)
    unexpected = [l for l in lines if not any(allowed(l, e) for e in allow)]
    stale = [e for e in allow if not any(allowed(l, e) for l in lines)]
    unexpected += [f"allowed-but-present {e}" for e in stale]
    for l in unexpected:
        print(l)
    return 1 if unexpected else 0


if __name__ == "__main__":
    sys.exit(main())
