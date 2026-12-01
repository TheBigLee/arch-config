#!/usr/bin/env bash
# Boot a fresh VM from the official Arch Linux cloud image for the
# fresh-install test. Unprivileged QEMU with user-mode networking: nothing on
# the host changes except files under $CI_VM_DIR.
# env: CI_VM_DIR (~/.cache/arch-config-ci), VM_SSH_PORT (2222), VM_MEM (8G),
#      VM_CPUS (nproc, max 4), VM_DISK (40G)
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
dir="${CI_VM_DIR:-$HOME/.cache/arch-config-ci}"
port="${VM_SSH_PORT:-2222}"
mem="${VM_MEM:-8G}"
cpus="${VM_CPUS:-$(( $(nproc) < 4 ? $(nproc) : 4 ))}"
disk="${VM_DISK:-40G}"
base_url=https://geo.mirror.pkgbuild.com/images/latest
image=Arch-Linux-x86_64-cloudimg.qcow2

retry() { # network steps only
  local i
  for i in 1 2 3; do "$@" && return 0; echo "retry $i/3: $*" >&2; sleep $((i * 15)); done
  return 1
}

"$here/stop-vm.sh"
mkdir -p "$dir/cache"
rm -f "$dir/disk.qcow2" "$dir/seed.iso" "$dir/id_ed25519" "$dir/id_ed25519.pub" "$dir/console.log"

# Image: keep the cached copy while it matches the published checksum.
retry curl -fsSL -o "$dir/cache/$image.SHA256" "$base_url/$image.SHA256"
if ! (cd "$dir/cache" && sha256sum -c --status "$image.SHA256" 2>/dev/null); then
  retry curl -fL --progress-bar -o "$dir/cache/$image" "$base_url/$image"
  (cd "$dir/cache" && sha256sum -c "$image.SHA256")
fi

qemu-img create -q -f qcow2 -F qcow2 -b "$dir/cache/$image" "$dir/disk.qcow2" "$disk"

ssh-keygen -q -t ed25519 -N '' -C arch-config-ci -f "$dir/id_ed25519"
seed="$(mktemp -d)"; trap 'rm -rf "$seed"' EXIT
sed -e "s|@SSH_PUBKEY@|$(cat "$dir/id_ed25519.pub")|" \
  "$here/vm/user-data.tmpl" > "$seed/user-data"
printf 'instance-id: ci-%s\nlocal-hostname: ci\n' "$(date +%s)" > "$seed/meta-data"
genisoimage -quiet -output "$dir/seed.iso" -volid cidata -joliet -rock "$seed/user-data" "$seed/meta-data"

qemu-system-x86_64 -enable-kvm -cpu host -m "$mem" -smp "$cpus" \
  -drive file="$dir/disk.qcow2",if=virtio \
  -drive file="$dir/seed.iso",if=virtio,format=raw,readonly=on \
  -netdev user,id=n0,hostfwd=tcp:127.0.0.1:"$port"-:22 -device virtio-net-pci,netdev=n0 \
  -display none -serial file:"$dir/console.log" \
  -daemonize -pidfile "$dir/qemu.pid"
echo "VM started, waiting for SSH on port $port"

fail() { echo "$*" >&2; echo "--- console.log (tail) ---" >&2; tail -40 "$dir/console.log" >&2; exit 1; }
# Probes get a hard timeout: QEMU's user-mode networking accepts the TCP
# connection even while the guest is down or rebooting, and ssh then waits
# for the server greeting forever (ConnectTimeout does not cover that).
probe() { timeout 20 "$here/vm-exec.sh" "$@"; }
wait_ssh() {
  for _ in $(seq 60); do probe true 2>/dev/null && return 0; sleep 5; done
  fail "no SSH after 5 min"
}
wait_ssh
"$here/vm-exec.sh" 'cloud-init status --wait >/dev/null' || fail "cloud-init failed: $("$here/vm-exec.sh" cloud-init status --long 2>&1)"

# The image can be weeks old. A real fresh install runs on a current system,
# so upgrade (kernel included) and reboot into it before handing over.
echo "Upgrading the image and rebooting"
# Keyring first: packager keys may have changed since the image was built.
retry "$here/vm-exec.sh" 'sudo pacman -Sy --noconfirm --needed archlinux-keyring >/dev/null && sudo pacman -Su --noconfirm >/dev/null'
boot_id="$(probe cat /proc/sys/kernel/random/boot_id)"
probe 'sudo systemctl reboot' 2>/dev/null || true
# Wait for the new boot, not just for SSH: a slow shutdown can still answer.
for _ in $(seq 60); do
  now="$(probe cat /proc/sys/kernel/random/boot_id 2>/dev/null || true)"
  [[ -n "$now" && "$now" != "$boot_id" ]] && break
  sleep 5
done
[[ -n "$now" && "$now" != "$boot_id" ]] || fail "VM did not come back from reboot within 5 min"
echo "VM ready"
