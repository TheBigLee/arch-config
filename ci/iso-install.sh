#!/usr/bin/env bash
# The ISO install test: install Arch the way a real machine is installed and
# check that it boots with LUKS and, after install.sh, with Secure Boot on.
#
#   1. boot the Arch ISO in a UEFI VM whose firmware is in Setup Mode
#   2. ci/iso/disk-setup.sh (CI only), then this checkout's pre-install.sh
#   3. ci/iso/ci-access.sh (CI only: SSH, passwordless sudo for ci)
#   4. boot the installed disk, typing the LUKS passphrase over serial
#   5. check the boot: primary UKI entry, LUKS root, hostname
#
# Safe to run locally (unprivileged QEMU, see ci/start-iso-vm.sh). Needs
# qemu, edk2-ovmf (Arch) or ovmf (Ubuntu), genisoimage and socat.
# env: CI_LOG_DIR (default ./ci-logs), plus the ci/start-iso-vm.sh settings
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
source "$here/ci/iso/env.sh"
logs="${CI_LOG_DIR:-$here/ci-logs}"
mkdir -p "$logs"
vm() { "$here/ci/vm-exec.sh" "$@"; }
root() { VM_USER=root "$here/ci/vm-exec.sh" "$@"; }
group() { echo "::group::$*"; }
endgroup() { echo "::endgroup::"; }

on_failure() {
  echo "::group::VM journal (last 200 lines)"
  vm 'sudo journalctl -b --no-pager | tail -200' 2>/dev/null || true
  echo "::endgroup::"
  echo "::group::serial console (tail)"
  tail -c 6000 "$iso_log" 2>/dev/null | tr -d '\033' || true
  echo "::endgroup::"
}
trap on_failure ERR
trap '"$here/ci/stop-vm.sh"; cp "$iso_log" "$logs/" 2>/dev/null || true' EXIT

group "Boot the Arch ISO"
"$here/ci/start-iso-vm.sh"
VM_USER=root "$here/ci/sync-repo.sh"
endgroup

group "Disk setup (CI only) and pre-install.sh"
root "printf %s $(printf '%q' "$iso_luks_passphrase") > /root/luks.key && /root/arch-config/ci/iso/disk-setup.sh /dev/vda /root/luks.key"
root "cd /root/arch-config && LUKS_PART=/dev/vda2 EFI_PART=/dev/vda1 NEW_HOSTNAME=ci-uefi USERNAME=ci \
  ROOT_PASSWORD=$iso_password USER_PASSWORD=$iso_password \
  KERNEL_CMDLINE_EXTRA='console=tty0 console=ttyS0,115200' ./pre-install.sh" 2>&1 | tee "$logs/pre-install.log"
root "/root/arch-config/ci/iso/ci-access.sh $(printf '%q' "$(cat "$dir/id_ed25519.pub")")"
root 'efibootmgr' | tee "$logs/efibootmgr-iso.txt"
endgroup

group "First boot of the installed system"
root 'umount -R /mnt && cryptsetup close cryptlvm 2>/dev/null; systemctl poweroff' 2>/dev/null || true
pid="$(cat "$dir/$CI_VM_PIDFILE")"
for _ in $(seq 60); do kill -0 "$pid" 2>/dev/null || break; sleep 2; done
kill -0 "$pid" 2>/dev/null && { echo "VM did not power off" >&2; exit 1; }
"$here/ci/start-iso-vm.sh" --from-disk
"$here/ci/iso/unlock-boot.sh"
endgroup

group "Check the boot"
fail=0
check() { if eval "$2"; then echo "PASS: $1"; else echo "FAIL: $1"; fail=1; fi; }
boot="$(vm 'efibootmgr')"
echo "$boot" > "$logs/efibootmgr-first-boot.txt"
current="$(sed -n 's/^BootCurrent: //p' <<<"$boot")"
check "booted the 'Arch Linux' entry (Boot$current)" \
  "grep -qE '^Boot${current}\\*? Arch Linux(\s|$)' <<<\"\$boot\" && ! grep -qE '^Boot${current}\\*? Arch Linux \\(fallback\\)' <<<\"\$boot\""
check "root on /dev/mapper/vg0-root" '[[ "$(vm findmnt -no SOURCE /)" == /dev/mapper/vg0-root ]]'
check "root below a LUKS device" 'vm lsblk -no TYPE | grep -qx crypt'
check "hostname ci-uefi" '[[ "$(vm cat /etc/hostname)" == ci-uefi ]]'
endgroup
[[ $fail == 0 ]]
