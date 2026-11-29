#!/usr/bin/env python3
"""Compare two hypr-lua-record.lua recordings.

usage: hypr-lua-diff.py <baseline.json> <current.json> [--allow FILE]

Exit 0 when there are no unexpected differences, 1 otherwise.

Normalisation (forms that behave the same compare equal):
  - a function bind whose only effect is one dispatch == that dispatcher bind
  - a function bind whose only effect is one exec    == exec_cmd(<cmd>)
  - startup commands compare by their inner command (KooL's run-once/socket-wait
    wrapper is stripped), as a sorted multiset
  - paths under hypr/UserScripts/ compare equal to hypr/scripts/ (merged dirs)
  - bind `seq`, `shell` probes (popen) and empty-opts encodings are ignored;
    `execute:` shell commands are compared

Output lines:
  bind-removed <key> | bind-added <key> | bind-changed <key>: <a> -> <b>
  exec-removed <cmd> | exec-added <cmd>
  config <dotted.path>: <a> -> <b>
  <section> <name>: <a> -> <b>      (env, curves, animations, monitors, gestures, events)
  <section>[<i>]: <a> -> <b>        (window_rules, layer_rules, workspace_rules)
  shell-removed <cmd> | shell-added <cmd>
  allowed-but-present <allow entry>

Allow file entries (one per line, `#` comments):
  bind-removed <key>      exec-removed <substring>      <any output prefix>
"""
import argparse
import json
import re
import sys

# Greedy prefix: the command follows the wrapper's LAST `fi; `.
WRAPPED = re.compile(r".*fi; (.*?)' >>'[^']*' 2>&1 & }$", re.S)


def inner_cmd(cmd: str) -> str:
    m = WRAPPED.search(cmd)
    return m.group(1).replace("'\\''", "'") if m else cmd


def norm_action(a):
    if isinstance(a, dict) and "effects" in a:
        e = a["effects"]
        ex, dp, cf = e.get("exec") or [], e.get("dispatch") or [], e.get("config") or {}
        if not e.get("error") and not cf:
            if len(dp) == 1 and not ex:
                return dp[0]
            if len(ex) == 1 and not dp:
                return {"dsp": "exec_cmd", "args": [ex[0]]}
    return a


def moved_scripts(x):
    """hypr/UserScripts/ was merged into hypr/scripts/: compare paths as moved."""
    if isinstance(x, str):
        return x.replace("/.config/hypr/UserScripts/", "/.config/hypr/scripts/")
    if isinstance(x, list):
        return [moved_scripts(v) for v in x]
    if isinstance(x, dict):
        return {k: moved_scripts(v) for k, v in x.items()}
    return x


def norm_bind(b):
    opts = b.get("opts") or {}
    return moved_scripts({"action": norm_action(b.get("action")), "opts": opts if opts != [] else {}})


def j(x) -> str:
    return json.dumps(x, sort_keys=True)


def flatten(prefix, x, out):
    if isinstance(x, dict) and x:
        for k, v in x.items():
            flatten(f"{prefix}.{k}" if prefix else k, v, out)
    else:
        out[prefix] = x
    return out


def keyed_diff(name, a, b, lines):
    for k in sorted(set(a) | set(b)):
        if j(a.get(k)) != j(b.get(k)):
            lines.append(f"{name} {k}: {j(a.get(k))} -> {j(b.get(k))}")


def list_diff(name, a, b, lines):
    for i in range(max(len(a), len(b))):
        x = a[i] if i < len(a) else None
        y = b[i] if i < len(b) else None
        if j(x) != j(y):
            lines.append(f"{name}[{i}]: {j(x)} -> {j(y)}")


def multiset_diff(removed, added, a, b, lines):
    from collections import Counter
    ca, cb = Counter(a), Counter(b)
    for k in sorted((ca - cb).elements()):
        lines.append(f"{removed} {k}")
    for k in sorted((cb - ca).elements()):
        lines.append(f"{added} {k}")


def diff(a: dict, b: dict) -> list:
    lines = []
    ba = {k: [norm_bind(x) for x in v] for k, v in (a.get("binds") or {}).items()}
    bb = {k: [norm_bind(x) for x in v] for k, v in (b.get("binds") or {}).items()}
    for k in sorted(ba.keys() - bb.keys()):
        lines.append(f"bind-removed {k}")
    for k in sorted(bb.keys() - ba.keys()):
        lines.append(f"bind-added {k}")
    for k in sorted(ba.keys() & bb.keys()):
        if j(ba[k]) != j(bb[k]):
            lines.append(f"bind-changed {k}: {j(ba[k])} -> {j(bb[k])}")

    multiset_diff("exec-removed", "exec-added",
                  [moved_scripts(inner_cmd(c)) for c in a.get("exec") or []],
                  [moved_scripts(inner_cmd(c)) for c in b.get("exec") or []], lines)

    fa, fb = flatten("", a.get("config") or {}, {}), flatten("", b.get("config") or {}, {})
    keyed_diff("config", fa, fb, lines)

    for sec in ("env", "curves", "animations"):
        keyed_diff(sec, a.get(sec) or {}, b.get(sec) or {}, lines)
    ma = {str(m.get("output")): m for m in a.get("monitors") or []}
    mb = {str(m.get("output")): m for m in b.get("monitors") or []}
    keyed_diff("monitors", ma, mb, lines)
    for sec in ("window_rules", "layer_rules", "workspace_rules", "gestures"):
        list_diff(sec, a.get(sec) or [], b.get(sec) or [], lines)
    multiset_diff("event-removed", "event-added", a.get("events") or [], b.get("events") or [], lines)
    multiset_diff("shell-removed", "shell-added",
                  [s for s in a.get("shell") or [] if s.startswith("execute:")],
                  [s for s in b.get("shell") or [] if s.startswith("execute:")], lines)
    multiset_diff("dispatch-removed", "dispatch-added",
                  [j(d) for d in a.get("dispatch") or []], [j(d) for d in b.get("dispatch") or []], lines)
    return lines


def allowed(line: str, entry: str) -> bool:
    if entry.startswith("bind-removed "):
        return line == entry
    if entry.startswith("exec-removed "):
        return line.startswith("exec-removed ") and entry[len("exec-removed "):] in line
    return line.startswith(entry)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("baseline")
    ap.add_argument("current")
    ap.add_argument("--allow")
    args = ap.parse_args()
    a, b = (json.load(open(p)) for p in (args.baseline, args.current))
    lines = diff(a, b)
    allow = []
    if args.allow:
        for raw in open(args.allow).read().splitlines():
            e = raw.split("#", 1)[0].strip()
            if e:
                allow.append(e)
    unexpected = [l for l in lines if not any(allowed(l, e) for e in allow)]
    unexpected += [f"allowed-but-present {e}" for e in allow if not any(allowed(l, e) for l in lines)]
    for l in unexpected:
        print(l)
    return 1 if unexpected else 0


if __name__ == "__main__":
    sys.exit(main())
