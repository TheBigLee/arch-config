#!/usr/bin/env bash
# The chezmoi wallust bootstrap must not fail when the default wallpaper is
# missing from the Wallpaper-Bank clone (upstream renamed or removed it).
set -uo pipefail
s="$(mktemp -d)"; trap 'rm -rf "$s"' EXIT
src="${CHEZMOI_SOURCE:-$HOME/.local/share/chezmoi}"
chezmoi execute-template --source "$src" < "$src/run_onchange_after_10-wallust-bootstrap.sh.tmpl" > "$s/boot.sh"
mkdir -p "$s/home/Pictures/wallpapers/wallpapers/Other" "$s/bin"
cp /usr/share/sddm/themes/simple_sddm_2/Previews/1.png "$s/home/Pictures/wallpapers/wallpapers/Other/some.png"
for c in bash env cp mkdir dirname find head sort; do ln -s "$(command -v $c)" "$s/bin/"; done  # no wallust
fail=0
if HOME="$s/home" XDG_CONFIG_HOME="$s/home/.config" PATH="$s/bin" bash "$s/boot.sh" >"$s/out" 2>&1; then
  echo "PASS: bootstrap succeeds without Fuji-Dark"
else echo "FAIL: bootstrap failed:"; cat "$s/out"; fail=1; fi
[[ -s "$s/home/.config/hypr/wallpaper_effects/.wallpaper_current" ]] \
  && echo "PASS: a wallpaper was seeded" || { echo "FAIL: no wallpaper seeded"; fail=1; }
exit $fail
