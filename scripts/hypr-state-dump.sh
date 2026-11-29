#!/usr/bin/env bash
# Dump Hyprland's live state (plus GTK/Qt theme settings) into <outdir> for
# before/after comparison with hypr-state-diff.py. Needs a running session.
#
# Limitation (Hyprland 0.57 Lua config): `hyprctl binds` shows Lua binds as
# HL.Dispatcher(<name>) with a registration index as arg, not the command,
# and there is no hyprctl dump for window/layer rules.
set -euo pipefail

out="${1:?usage: hypr-state-dump.sh <outdir>}"
mkdir -p "$out"

hyprctl -j binds          > "$out/binds.json"
hyprctl -j monitors all   > "$out/monitors.json"
hyprctl -j workspacerules > "$out/workspacerules.json"
hyprctl -j layers         > "$out/layers.json"
hyprctl -j animations     > "$out/animations.json" 2>/dev/null || true

# Every config option value: {name: getoption-json}
hyprctl -j descriptions | python3 -c '
import json, subprocess, sys
names = [d["name"] for d in json.load(sys.stdin)]
batch = ";".join(f"getoption {n}" for n in names)
raw = subprocess.run(["hyprctl", "-j", "--batch", batch], capture_output=True, text=True, check=True).stdout
# Batch responses are separated by blank lines. A few option types answer
# with plain text ("invalid type (internal error)"); keep those as strings.
vals = []
for chunk in raw.strip().split("\n\n\n"):
    try:
        vals.append(json.loads(chunk))
    except json.JSONDecodeError:
        vals.append(chunk.strip())
if len(vals) != len(names):
    sys.exit(f"expected {len(names)} option values, got {len(vals)}")
json.dump(dict(zip(names, vals)), sys.stdout, indent=1, sort_keys=True)
' > "$out/options.json"

for k in gtk-theme icon-theme cursor-theme cursor-size color-scheme font-name; do
  printf '%s=%s\n' "$k" "$(gsettings get org.gnome.desktop.interface "$k")"
done > "$out/gsettings.txt"

cat "${XDG_CONFIG_HOME:-$HOME/.config}/Kvantum/kvantum.kvconfig" > "$out/kvantum.txt"

{ fc-match monospace; fc-match sans; } > "$out/fonts.txt"
