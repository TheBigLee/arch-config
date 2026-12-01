#!/usr/bin/env bash
# Check that the running CI VM is a normal Arch machine: systemd,
# passwordless-sudo ci user with a session bus, TERM set, current kernel,
# hostname ci, freezable repos (the freeze is undone again), exec /tmp, stock
# pacman.conf, plain /etc/hosts and a grown root filesystem.
# Runs against the VM from ci/start-vm.sh; exit 1 if any check fails.
set -uo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
fail=0
ok() { echo "PASS: $*"; }
no() { echo "FAIL: $*"; fail=1; }
vm() { "$here/ci/vm-exec.sh" "$@"; }

state="$(vm systemctl is-system-running 2>/dev/null)"
[[ "$state" == running || "$state" == degraded ]] && ok "systemd ($state)" || no "systemd state '$state'"
vm sudo -n true && ok "sudo" || no "sudo needs a password"
out="$(vm systemctl --user is-system-running 2>&1)"
grep -q 'Failed to connect to bus' <<<"$out" && no "user bus: $out" || ok "user bus ($out)"
# Like a console login: TERM is set (package test suites rely on it).
[[ -n "$(vm 'echo $TERM')" ]] && ok "TERM set ($(vm 'echo $TERM'))" || no "TERM unset"
# Like a freshly installed, current system: the running kernel's modules are
# on disk (the image was upgraded and rebooted), so services can load them.
vm 'test -d "/usr/lib/modules/$(uname -r)"' && ok "running kernel modules present" || no "running kernel modules missing (upgraded without reboot)"
vm 'sudo pacman -Sy >/dev/null && pacman -Qu | grep -q "^linux "' && no "kernel upgrade pending" || ok "kernel current"
[[ "$(vm uname -n)" == ci ]] && ok "hostname" || no "hostname is '$(vm uname -n)'"
# freeze-repos.sh: pacman then syncs from a local copy of the current
# databases, so later syncs see exactly the same repos.
vm 'sudo cp /etc/pacman.d/mirrorlist /etc/pacman.d/mirrorlist.check-vm' \
  && vm 'sudo pacman -Sy >/dev/null' && "$here/ci/freeze-repos.sh" \
  && ok "freeze-repos ran" || no "freeze-repos failed"
[[ "$(vm grep -c '^Server = file:///srv/ci-repo/' /etc/pacman.d/mirrorlist)" == 1 ]] \
  && ok "frozen mirrorlist" || no "mirrorlist not frozen"
a="$(vm 'sudo pacman -Sy >/dev/null && { pacman -Qu || true; }')" && b="$(vm 'sudo pacman -Sy >/dev/null && { pacman -Qu || true; }')" \
  && [[ "$a" == "$b" ]] && ok "frozen repos sync and are stable" || no "frozen repos do not sync or changed"
vm 'f=$(mktemp) && printf "#!/bin/sh\nexit 0\n" > "$f" && chmod +x "$f" && "$f"' && ok "/tmp exec" || no "/tmp noexec"
vm grep -q '^#\[multilib\]' /etc/pacman.conf && ok "stock pacman.conf" || no "pacman.conf has no #[multilib]"
vm mountpoint -q /etc/hosts && no "/etc/hosts is a mount" || ok "plain /etc/hosts"
avail="$(vm df --output=avail -BG / | tail -1 | tr -dc 0-9)"
[[ "${avail:-0}" -ge 30 ]] && ok "disk grown (${avail}G free)" || no "disk only ${avail:-?}G free"
# Undo the freeze so the install runs use the normal mirror.
vm 'sudo mv /etc/pacman.d/mirrorlist.check-vm /etc/pacman.d/mirrorlist && sudo rm -rf /srv/ci-repo && sudo pacman -Sy >/dev/null' \
  && ok "freeze undone" || no "could not undo the freeze"
exit $fail
