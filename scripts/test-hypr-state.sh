#!/usr/bin/env bash
# Self-test for hypr-state-dump.sh / hypr-state-diff.py. Needs a running Hyprland session.
# Temporarily unbinds SUPER+A (hyprctl eval, Lua config) and restores it with `hyprctl reload`.
set -uo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
tmp="$(mktemp -d)"
trap 'hyprctl reload >/dev/null; rm -rf "$tmp"' EXIT
fail=0

"$here/hypr-state-dump.sh" "$tmp/a" && "$here/hypr-state-dump.sh" "$tmp/b" || { echo "FAIL: dump errored"; exit 1; }
for f in binds.json options.json monitors.json workspacerules.json layers.json gsettings.txt kvantum.txt fonts.txt; do
  [[ -s "$tmp/a/$f" ]] || { echo "FAIL: missing $f"; fail=1; }
done

if "$here/hypr-state-diff.py" "$tmp/a" "$tmp/b" >"$tmp/out1"; then echo "PASS: unchanged session matches"
else echo "FAIL: unchanged session differs:"; cat "$tmp/out1"; fail=1; fi

hyprctl eval 'hl.unbind("SUPER + A")' >/dev/null
"$here/hypr-state-dump.sh" "$tmp/c"
if "$here/hypr-state-diff.py" "$tmp/a" "$tmp/c" >"$tmp/out2"; then echo "FAIL: removed bind not detected"; fail=1
elif grep -q 'bind-removed 64 A' "$tmp/out2" && [[ $(grep -c '^bind-' "$tmp/out2") -eq 1 ]]; then echo "PASS: removed SUPER+A detected"
else echo "FAIL: unexpected diff output:"; cat "$tmp/out2"; fail=1; fi

printf 'bind-removed 64 A \n' > "$tmp/allow"
if "$here/hypr-state-diff.py" "$tmp/a" "$tmp/c" --allow "$tmp/allow" >"$tmp/out3"; then echo "PASS: allow file accepts removal"
else echo "FAIL: allow file not honoured:"; cat "$tmp/out3"; fail=1; fi

if "$here/hypr-state-diff.py" "$tmp/a" "$tmp/b" --allow "$tmp/allow" >"$tmp/out4"; then echo "FAIL: stale allow entry not reported"; fail=1
elif grep -q 'allowed-but-present' "$tmp/out4"; then echo "PASS: stale allow entry reported"
else echo "FAIL: unexpected output:"; cat "$tmp/out4"; fail=1; fi

# A Lua function bind and a direct dispatcher bind with the same description
# are both Lua binds: hyprctl can't show either command (hypr-lua-diff.py checks those).
mkdir -p "$tmp/f1" "$tmp/f2"
cp "$tmp/a/"* "$tmp/f1/"; cp "$tmp/a/"* "$tmp/f2/"
echo '[{"modmask":64,"key":"1","submap":"","dispatcher":"function: 0x1","arg":"","description":"workspace 1"}]' > "$tmp/f1/binds.json"
echo '[{"modmask":64,"key":"1","submap":"","dispatcher":"HL.Dispatcher(focus)","arg":"5","description":"workspace 1"}]' > "$tmp/f2/binds.json"
"$here/hypr-state-diff.py" "$tmp/f1" "$tmp/f2" >"$tmp/out5" && echo "PASS: function == HL.Dispatcher bind" || { echo "FAIL: function vs dispatcher reported:"; cat "$tmp/out5"; fail=1; }

# Hyprland lists curves in a different order after a restart: same set, no difference.
mkdir -p "$tmp/o1" "$tmp/o2"
cp "$tmp/a/"* "$tmp/o1/"; cp "$tmp/a/"* "$tmp/o2/"
echo '[[{"name":"a","speed":1}],[{"name":"x","X0":0},{"name":"y","X0":1}]]' > "$tmp/o1/animations.json"
echo '[[{"name":"a","speed":1}],[{"name":"y","X0":1},{"name":"x","X0":0}]]' > "$tmp/o2/animations.json"
"$here/hypr-state-diff.py" "$tmp/o1" "$tmp/o2" >"$tmp/out6" && echo "PASS: reordered curves match" || { echo "FAIL: reordered curves reported:"; cat "$tmp/out6"; fail=1; }
echo '[[{"name":"a","speed":1}],[{"name":"y","X0":2},{"name":"x","X0":0}]]' > "$tmp/o2/animations.json"
"$here/hypr-state-diff.py" "$tmp/o1" "$tmp/o2" >"$tmp/out7" && { echo "FAIL: changed curve not detected"; fail=1; } || echo "PASS: changed curve detected"
exit $fail
