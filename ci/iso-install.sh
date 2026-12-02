#!/usr/bin/env bash
# The ISO install test: install Arch the way a real machine is installed and
# check that it boots with LUKS and, after install.sh, with Secure Boot on.
#
#   1. boot the Arch ISO in a UEFI VM whose firmware is in Setup Mode
#   2. ci/iso/disk-setup.sh (CI only), then this checkout's pre-install.sh
#   3. ci/iso/ci-access.sh (CI only: SSH, passwordless sudo for ci)
#   4. boot the installed disk, typing the LUKS passphrase over serial
#   5. check the boot: primary UKI entry, LUKS root, hostname
#   6. install.sh (pyinfra; host ci-uefi has Secure Boot on: sbctl enrolls
#      keys while the firmware is in Setup Mode and signs the UKIs)
#   7. reboot: Secure Boot enforcing, all images signed (check-secureboot.sh)
#   8. reinstall linux: the rebuilt UKIs must be signed again; reboot, check
#
# Safe to run locally (unprivileged QEMU, see ci/start-iso-vm.sh). Needs
# qemu, edk2-ovmf (Arch) or ovmf (Ubuntu), genisoimage and socat.
# env: CI_LOG_DIR (default ./ci-logs), plus the ci/start-iso-vm.sh settings
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
source "$here/ci/iso/env.sh"
source "$here/ci/check-secureboot.sh"
logs="${CI_LOG_DIR:-$here/ci-logs}"
mkdir -p "$logs"
vm() { "$here/ci/vm-exec.sh" "$@"; }
root() { VM_USER=root "$here/ci/vm-exec.sh" "$@"; }
group() { echo "::group::$*"; }
endgroup() { echo "::endgroup::"; }

on_failure() {
  echo "::group::VM journal (last 200 lines)"
  timeout 30 "$here/ci/vm-exec.sh" 'sudo journalctl -b --no-pager | tail -200' 2>/dev/null || true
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
check "booted the 'Arch Linux' entry" 'boot_current_is_primary "$boot"'
check "root on /dev/mapper/vg0-root" '[[ "$(vm findmnt -no SOURCE /)" == /dev/mapper/vg0-root ]]'
check "root below a LUKS device" 'vm lsblk -no TYPE | grep -qx crypt'
check "hostname ci-uefi" '[[ "$(vm cat /etc/hostname)" == ci-uefi ]]'
check "pre-install.sh cloned the config repo" 'vm test -d arch-config/.git'
endgroup
[[ $fail == 0 ]]

group "install.sh"
# Test this checkout, not the GitHub clone pre-install.sh made (checked
# above). sync-repo.sh only adds files, so start from an empty directory.
vm 'rm -rf ~/arch-config'
"$here/ci/sync-repo.sh"
vm 'CONFIG_PULL=0 ./arch-config/install.sh' 2>&1 | tee "$logs/install.log"
endgroup

group "Reboot with Secure Boot"
"$here/ci/iso/unlock-boot.sh" --reboot
"$here/ci/check-secureboot.sh" | tee "$logs/check-secureboot.txt"
endgroup

group "Kernel reinstall: UKIs re-signed"
vm 'sudo pacman -S --noconfirm linux' 2>&1 | tee "$logs/kernel-reinstall.log"
out="$(vm 'sudo sbctl verify 2>&1')"
echo "$out"
verify_clean "$out" || { echo "FAIL: unsigned EFI images after the kernel reinstall" >&2; exit 1; }
"$here/ci/iso/unlock-boot.sh" --reboot
"$here/ci/check-secureboot.sh" | tee "$logs/check-secureboot-after-kernel.txt"
endgroup
echo "PASS: ISO install with LUKS and Secure Boot"
