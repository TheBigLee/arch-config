#!/usr/bin/env bash
# The keybind search (KeyBinds.sh) must list the binds of the flat
# hypr/keybinds.lua (hl.bind("MODS + KEY", ...) form).
set -uo pipefail
src="${CHEZMOI_SOURCE:-$HOME/.local/share/chezmoi}/dot_config/hypr"
parser="$src/scripts/executable_keybinds_parser.py"
fail=0
out="$(python3 "$parser" "$src/keybinds.lua" 2>&1)"
for want in "SUPER+D — app launcher" "SUPER+SHIFT+K" "XF86AudioMute"; do
  grep -qF -- "$want" <<<"$out" && echo "PASS: lists $want" || { echo "FAIL: missing $want"; fail=1; }
done
n="$(grep -c ' — ' <<<"$out")"
[[ "$n" -ge 150 ]] && echo "PASS: $n binds listed" || { echo "FAIL: only $n binds listed"; fail=1; }
grep -q 'hypr_dir/keybinds.lua' "$src/scripts/executable_KeyBinds.sh" \
  && echo "PASS: KeyBinds.sh reads hypr/keybinds.lua" || { echo "FAIL: KeyBinds.sh reads old paths"; fail=1; }
exit $fail
