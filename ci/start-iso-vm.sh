#!/usr/bin/env bash
# Boot the UEFI VM of the ISO install test (ci/iso-install.sh): q35 with OVMF
# Secure Boot firmware whose NVRAM starts empty (Setup Mode, no keys), like a
# new machine whose keys sbctl will enroll. Unprivileged QEMU with user-mode
# networking: nothing on the host changes except files under $CI_VM_DIR and
# the serial socket (see ci/iso/env.sh).
#
#   ci/start-iso-vm.sh              new empty disk + fresh NVRAM, boot the
#                                   current Arch ISO, wait for SSH as root
#   ci/start-iso-vm.sh --from-disk  boot the installed disk with the same
#                                   NVRAM; does not wait (LUKS asks first,
#                                   see ci/iso/unlock-boot.sh)
#
# The serial console is a unix socket (type with ci/iso/serial-send.sh) and
# is logged to $CI_VM_DIR/iso-console.log.
# env: CI_VM_DIR, VM_SSH_PORT (2223), VM_MEM (8G), VM_CPUS (nproc, max 4),
#      VM_DISK (50G), ISO_URL_BASE
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
source "$here/iso/env.sh"
mem="${VM_MEM:-8G}"
cpus="${VM_CPUS:-$(( $(nproc) < 4 ? $(nproc) : 4 ))}"
disk_size="${VM_DISK:-50G}"
base_url="${ISO_URL_BASE:-https://geo.mirror.pkgbuild.com/iso/latest}"
iso=archlinux-x86_64.iso
from_disk=0
[[ "${1:-}" == --from-disk ]] && from_disk=1

retry() { # network steps only
  local i
  for i in 1 2 3; do "$@" && return 0; echo "retry $i/3: $*" >&2; sleep $((i * 15)); done
  return 1
}
fail() { echo "$*" >&2; echo "--- iso-console.log (tail) ---" >&2; tail -c 3000 "$iso_log" 2>/dev/null | tr -d '\033' >&2; exit 1; }

# Firmware: Ubuntu's ovmf package (GitHub runners) or Arch's edk2-ovmf.
code="" vars_tmpl=""
for pair in /usr/share/OVMF/OVMF_CODE_4M.secboot.fd:/usr/share/OVMF/OVMF_VARS_4M.fd \
            /usr/share/edk2/x64/OVMF_CODE.secboot.4m.fd:/usr/share/edk2/x64/OVMF_VARS.4m.fd; do
  if [[ -f "${pair%%:*}" && -f "${pair##*:}" ]]; then code="${pair%%:*}"; vars_tmpl="${pair##*:}"; break; fi
done
[[ -n "$code" ]] || fail "no OVMF Secure Boot firmware: install edk2-ovmf (Arch) or ovmf (Ubuntu)"

"$here/stop-vm.sh"
rm -f "$iso_sock"
mkdir -p "$dir/cache"

iso_args=()
if [[ $from_disk == 0 ]]; then
  rm -f "$iso_disk" "$iso_vars" "$dir/iso-seed.iso" "$dir/id_ed25519" "$dir/id_ed25519.pub" "$iso_log"
  # ISO: keep the cached copy while it matches the published checksum.
  retry curl -fsSL -o "$dir/cache/iso-sha256sums.txt" "$base_url/sha256sums.txt"
  sums="$(grep " $iso\$" "$dir/cache/iso-sha256sums.txt")" || fail "no $iso in sha256sums.txt"
  if ! (cd "$dir/cache" && sha256sum -c --status <<<"$sums" 2>/dev/null); then
    retry curl -fL --progress-bar -o "$dir/cache/$iso" "$base_url/$iso"
    (cd "$dir/cache" && sha256sum -c <<<"$sums")
  fi
  qemu-img create -q -f qcow2 "$iso_disk" "$disk_size"
  cp "$vars_tmpl" "$iso_vars"
  ssh-keygen -q -t ed25519 -N '' -C arch-config-ci -f "$dir/id_ed25519"
  seed="$(mktemp -d)"; trap 'rm -rf "$seed"' EXIT
  sed -e "s|@SSH_PUBKEY@|$(cat "$dir/id_ed25519.pub")|" "$here/iso/user-data.tmpl" > "$seed/user-data"
  printf 'instance-id: ci-iso-%s\n' "$(date +%s)" > "$seed/meta-data"
  genisoimage -quiet -output "$dir/iso-seed.iso" -volid cidata -joliet -rock "$seed/user-data" "$seed/meta-data"
  iso_args=(-cdrom "$dir/cache/$iso" -drive file="$dir/iso-seed.iso",if=virtio,format=raw,readonly=on)
else
  [[ -f "$iso_disk" && -f "$iso_vars" ]] || fail "--from-disk: no installed disk or NVRAM in $dir"
fi

qemu-system-x86_64 -enable-kvm -cpu host -m "$mem" -smp "$cpus" \
  -machine q35,smm=on -global driver=cfi.pflash01,property=secure,value=on \
  -drive if=pflash,format=raw,unit=0,readonly=on,file="$code" \
  -drive if=pflash,format=raw,unit=1,file="$iso_vars" \
  -drive file="$iso_disk",if=virtio,format=qcow2 \
  "${iso_args[@]}" \
  -netdev user,id=n0,hostfwd=tcp:127.0.0.1:"$VM_SSH_PORT"-:22 -device virtio-net-pci,netdev=n0 \
  -chardev socket,id=s0,path="$iso_sock",server=on,wait=off,logfile="$iso_log",logappend=on \
  -serial chardev:s0 -display none \
  -daemonize -pidfile "$dir/$CI_VM_PIDFILE"

if [[ $from_disk == 1 ]]; then echo "VM started from disk"; exit 0; fi

echo "VM started from the ISO, waiting for SSH on port $VM_SSH_PORT"
# Hard timeout per probe: user-mode networking accepts the TCP connection
# before the guest's sshd is up (see ci/start-vm.sh).
for _ in $(seq 60); do
  timeout 20 env VM_USER=root "$here/vm-exec.sh" true 2>/dev/null && { echo "live ISO ready"; exit 0; }
  sleep 5
done
fail "no SSH to the live ISO after 5 min"
