#!/usr/bin/env bash
# Check the installed ISO-test VM (ci/iso-install.sh) after a boot: Secure
# Boot enforcing with our keys, every EFI image signed, booted from the
# primary UKI entry, root on LUKS. PASS/FAIL lines, exit 1 if any fails.
# The parsing functions can be sourced (scripts/test-check-secureboot.sh).
# Runs on the host (needs jq) against the VM over SSH.

# sbctl status --json: Secure Boot on and out of Setup Mode (keys enrolled).
sb_status_ok() {
  jq -e '.secure_boot == true and .setup_mode == false' <<<"$1" >/dev/null 2>&1 || return 1
}

# sbctl verify: something was verified, and nothing is unsigned.
verify_clean() {
  grep -q 'is signed' <<<"$1" && ! grep -q 'is not signed' <<<"$1"
}

# efibootmgr: the BootCurrent entry is labelled exactly "Arch Linux".
boot_current_is_primary() {
  local current
  current="$(sed -n 's/^BootCurrent: //p' <<<"$1")"
  [[ -n "$current" ]] && grep -qP "^Boot${current}\\*? Arch Linux\\t" <<<"$1"
}

main() {
  local here fail=0 out
  here="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
  vm() { "$here/ci/vm-exec.sh" "$@"; }
  ok() { echo "PASS: $*"; }
  no() { echo "FAIL: $*"; fail=1; }

  out="$(vm 'sudo sbctl status --json')"
  sb_status_ok "$out" && ok "Secure Boot enforcing, Setup Mode off" || no "sbctl status: $out"
  out="$(vm 'sudo sbctl verify 2>&1')"
  verify_clean "$out" && ok "all EFI images signed" || no "sbctl verify:"$'\n'"$out"
  out="$(vm 'efibootmgr')"
  boot_current_is_primary "$out" && ok "booted the 'Arch Linux' entry" || no "efibootmgr:"$'\n'"$out"
  [[ "$(vm findmnt -no SOURCE /)" == /dev/mapper/vg0-root ]] && vm 'lsblk -no TYPE | grep -qx crypt' \
    && ok "root on LVM inside LUKS" || no "root is not /dev/mapper/vg0-root on LUKS"
  return $fail
}

if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
  set -uo pipefail
  main
fi
