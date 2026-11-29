#!/usr/bin/env bash
# Self-test for hypr-lua-record.lua: records the effective Hyprland Lua config
# without running Hyprland, and detects a changed bind command.
set -uo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
tmp="$(mktemp -d)"; trap 'rm -rf "$tmp"' EXIT
fail=0
cfg="${XDG_CONFIG_HOME:-$HOME/.config}"

lua5.4 "$here/hypr-lua-record.lua" "$cfg" > "$tmp/a.json" 2>"$tmp/a.err" || { echo "FAIL: recorder errored: $(tail -3 "$tmp/a.err")"; exit 1; }
python3 - "$tmp/a.json" <<'PY' || fail=1
import json, sys
s = json.load(open(sys.argv[1]))
ok = True
def check(cond, msg):
    global ok
    print(("PASS: " if cond else "FAIL: ") + msg); ok &= cond
b = s.get("binds", {})
check(len(b) >= 150, f"binds recorded ({len(b)})")
check(len(b.get("|ALT + Tab", [])) == 2, "both ALT + Tab binds kept (same chord, two actions)")
import subprocess
live = len(json.loads(subprocess.run(["hyprctl", "-j", "binds"], capture_output=True, text=True).stdout))
check(sum(len(v) for v in b.values()) == live, f"bind count matches hyprctl ({live}): {sum(len(v) for v in b.values())}")
check("|SUPER + A" in b and "OverviewToggle.sh" in json.dumps(b["|SUPER + A"]), "SUPER + A runs OverviewToggle.sh")
check(s.get("config", {}).get("dwindle", {}).get("smart_split") is True, "dwindle.smart_split = true")
check(any("blueman-applet" in c for c in s.get("exec", [])), "blueman-applet in startup")
check(any(m.get("output") == "DP-1" and m.get("position") == "1920x0" for m in s.get("monitors", [])), "DP-1 at 1920x0")
check(len(s.get("window_rules", [])) > 0 and len(s.get("layer_rules", [])) > 0, "window and layer rules recorded")
sys.exit(0 if ok else 1)
PY

# Changing one bind command in a copy must change the recorded state.
cp -a "$cfg/hypr" "$tmp/hypr"
grep -rl 'OverviewToggle.sh' "$tmp/hypr" --include='*.lua' | head -1 | xargs sed -i 's/OverviewToggle\.sh/OverviewToggleX.sh/'
mkdir -p "$tmp/cfg" && mv "$tmp/hypr" "$tmp/cfg/hypr"
lua5.4 "$here/hypr-lua-record.lua" "$tmp/cfg" > "$tmp/b.json" 2>/dev/null
if cmp -s "$tmp/a.json" "$tmp/b.json"; then echo "FAIL: changed bind command not detected"; fail=1
else echo "PASS: changed bind command detected"; fi

# Same input twice → identical output (deterministic).
lua5.4 "$here/hypr-lua-record.lua" "$cfg" > "$tmp/c.json" 2>/dev/null
cmp -s "$tmp/a.json" "$tmp/c.json" && echo "PASS: deterministic" || { echo "FAIL: output not deterministic"; fail=1; }
# Output must not depend on the live session's instance signature.
HYPRLAND_INSTANCE_SIGNATURE=other-session lua5.4 "$here/hypr-lua-record.lua" "$cfg" > "$tmp/d.json" 2>/dev/null
cmp -s "$tmp/a.json" "$tmp/d.json" && echo "PASS: independent of HYPRLAND_INSTANCE_SIGNATURE" || { echo "FAIL: depends on HYPRLAND_INSTANCE_SIGNATURE"; fail=1; }
exit $fail
