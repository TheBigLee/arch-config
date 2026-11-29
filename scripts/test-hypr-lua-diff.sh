#!/usr/bin/env bash
# Self-test for hypr-lua-diff.py using small hand-written recordings.
set -uo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
t="$(mktemp -d)"; trap 'rm -rf "$t"' EXIT
fail=0
# Mirrors KooL's real wrapper: several `fi;` before the command.
wrap() { printf "test -e '/tmp/m' || { touch '/tmp/m' && sh -c 'while x; do if y; then break; fi; done; if z; then w; fi; %s' >>'/tmp/log' 2>&1 & }" "$1"; }

cat > "$t/base.json" <<JSON
{"binds": {"|SUPER + 1": [{"action": {"effects": {"exec": [], "dispatch": [{"dsp": "focus", "args": [{"workspace": 1}]}], "config": []}}, "opts": {"description": "ws 1"}, "seq": 1}],
           "|SUPER + R": [{"action": {"dsp": "exec_cmd", "args": ["rainbow.sh"]}, "opts": [], "seq": 2}]},
 "exec": ["$(wrap nm-applet)", "$(wrap rainbow.sh)"],
 "config": {"general": {"gaps_in": 4}}, "env": {"A": "1"}, "monitors": [], "shell": ["popen: ls /sys"]}
JSON
# Same behaviour written directly: dispatcher instead of closure, plain exec, different seq/shell.
cat > "$t/same.json" <<JSON
{"binds": {"|SUPER + 1": [{"action": {"dsp": "focus", "args": [{"workspace": 1}]}, "opts": {"description": "ws 1"}, "seq": 7}],
           "|SUPER + R": [{"action": {"dsp": "exec_cmd", "args": ["rainbow.sh"]}, "opts": {}, "seq": 8}]},
 "exec": ["nm-applet", "rainbow.sh"],
 "config": {"general": {"gaps_in": 4}}, "env": {"A": "1"}, "monitors": [], "shell": []}
JSON
cat > "$t/changed.json" <<JSON
{"binds": {"|SUPER + 1": [{"action": {"dsp": "focus", "args": [{"workspace": 2}]}, "opts": {"description": "ws 1"}, "seq": 1}]},
 "exec": ["nm-applet"],
 "config": {"general": {"gaps_in": 5}}, "env": {"A": "1"}, "monitors": [], "shell": []}
JSON
printf 'bind-removed |SUPER + R\nexec-removed rainbow.sh\n' > "$t/allow"

"$here/hypr-lua-diff.py" "$t/base.json" "$t/same.json" > "$t/o1" && echo "PASS: equivalent forms match" || { echo "FAIL: equivalent forms differ:"; cat "$t/o1"; fail=1; }
if "$here/hypr-lua-diff.py" "$t/base.json" "$t/changed.json" > "$t/o2"; then echo "FAIL: changes not detected"; fail=1
else
  for want in 'bind-changed |SUPER + 1' 'bind-removed |SUPER + R' 'exec-removed rainbow.sh' 'config general.gaps_in'; do
    grep -qF "$want" "$t/o2" && echo "PASS: reports $want" || { echo "FAIL: missing '$want' in:"; cat "$t/o2"; fail=1; }
  done
fi
"$here/hypr-lua-diff.py" "$t/base.json" "$t/changed.json" --allow "$t/allow" > "$t/o3"
if grep -q 'rainbow' "$t/o3"; then echo "FAIL: allowed entries still reported"; fail=1; else echo "PASS: allow file honoured"; fi
"$here/hypr-lua-diff.py" "$t/base.json" "$t/same.json" --allow "$t/allow" > "$t/o4"
grep -q 'allowed-but-present bind-removed |SUPER + R' "$t/o4" && echo "PASS: stale allow reported" || { echo "FAIL: stale allow not reported"; cat "$t/o4"; fail=1; }
# Scripts moved from hypr/UserScripts/ to hypr/scripts/ compare equal.
cat > "$t/us1.json" <<JSON
{"binds": {"|SUPER + M": [{"action": {"dsp": "exec_cmd", "args": ["\$HOME/.config/hypr/UserScripts/RofiBeats.sh"]}, "opts": {}, "seq": 1}]}}
JSON
cat > "$t/us2.json" <<JSON
{"binds": {"|SUPER + M": [{"action": {"dsp": "exec_cmd", "args": ["\$HOME/.config/hypr/scripts/RofiBeats.sh"]}, "opts": {}, "seq": 1}]}}
JSON
"$here/hypr-lua-diff.py" "$t/us1.json" "$t/us2.json" > "$t/o5" && echo "PASS: UserScripts/ -> scripts/ move is equal" || { echo "FAIL: script move reported:"; cat "$t/o5"; fail=1; }
exit $fail
