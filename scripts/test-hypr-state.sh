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

exit $fail
