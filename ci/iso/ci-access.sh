#!/usr/bin/env bash
# CI ONLY: after pre-install.sh, give the test access to the installed system
# in /mnt (run from the live ISO). A real install has none of this; each
# change is printed with CI-ONLY: so the log shows what the test added.
#
#   ci-access.sh <ssh-pubkey>
#
# - openssh, sshd enabled, the key for user ci (the test drives it over SSH)
# - passwordless sudo for ci, as on the cloud-image VM (install.sh then runs
#   without a password prompt)
# - lingering for ci: a user manager and session bus, as after a login
# - jq, for ci/check-secureboot.sh
set -euo pipefail
[[ -d /run/archiso ]] || { echo "refusing: not running on the Arch ISO" >&2; exit 1; }
[[ $# -eq 1 ]] || { echo "usage: $0 <ssh-pubkey>" >&2; exit 2; }
pubkey="$1"
say() { echo "CI-ONLY: $*"; }

say "install openssh jq, enable sshd"
arch-chroot /mnt pacman -S --noconfirm --needed openssh jq >/dev/null
arch-chroot /mnt systemctl enable sshd

say "authorized key for ci"
install -d -m 700 /mnt/home/ci/.ssh
printf '%s\n' "$pubkey" > /mnt/home/ci/.ssh/authorized_keys
chmod 600 /mnt/home/ci/.ssh/authorized_keys
arch-chroot /mnt chown -R ci:ci /home/ci/.ssh

say "passwordless sudo for ci"
echo 'ci ALL=(ALL) NOPASSWD: ALL' > /mnt/etc/sudoers.d/90-ci
chmod 0440 /mnt/etc/sudoers.d/90-ci
arch-chroot /mnt visudo -cf /etc/sudoers.d/90-ci

say "linger for ci"
mkdir -p /mnt/var/lib/systemd/linger
touch /mnt/var/lib/systemd/linger/ci
