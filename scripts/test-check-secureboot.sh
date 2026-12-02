#!/usr/bin/env bash
# Tests for the parsing in ci/check-secureboot.sh, on canned sbctl and
# efibootmgr output: each check fails for the state it exists to catch.
set -uo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
# shellcheck source=../ci/check-secureboot.sh
source "$here/ci/check-secureboot.sh"
fail=0
expect() { # expect <0|1> <name> <cmd...>
  local want="$1" name="$2"; shift 2
  "$@" >/dev/null 2>&1; local got=$?
  [[ $got == "$want" ]] && echo "PASS: $name" || { echo "FAIL: $name (rc $got, want $want)"; fail=1; }
}

expect 0 "secure boot on, setup mode off" sb_status_ok '{"secure_boot":true,"setup_mode":false}'
expect 1 "secure boot off" sb_status_ok '{"secure_boot":false,"setup_mode":false}'
expect 1 "still in setup mode" sb_status_ok '{"secure_boot":true,"setup_mode":true}'
expect 1 "no json" sb_status_ok ''

signed=$'Verifying file database and EFI images in /efi...\n✓ /efi/EFI/Linux/arch-linux.efi is signed\n✓ /efi/EFI/Linux/arch-linux-fallback.efi is signed'
expect 0 "all images signed" verify_clean "$signed"
expect 1 "an unsigned UKI" verify_clean "$signed"$'\n✗ /efi/EFI/Linux/arch-linux.efi is not signed'
expect 1 "empty verify output" verify_clean ''

entries=$'Boot0009* Arch Linux (fallback)\tHD(1,GPT,x)/EFI\\Linux\\arch-linux-fallback.efi\nBoot000A* Arch Linux\tHD(1,GPT,x)/EFI\\Linux\\arch-linux.efi\nBoot0002* UEFI QEMU DVD-ROM QM00005 \tPciRoot(0x0)'
expect 0 "booted the primary entry" boot_current_is_primary $'BootCurrent: 000A\n'"$entries"
expect 1 "booted the fallback entry" boot_current_is_primary $'BootCurrent: 0009\n'"$entries"
expect 1 "booted the DVD" boot_current_is_primary $'BootCurrent: 0002\n'"$entries"
expect 1 "no BootCurrent" boot_current_is_primary "$entries"
exit $fail
