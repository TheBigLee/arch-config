# Sourced by the ISO install scripts (ci/start-iso-vm.sh, ci/iso-install.sh,
# ci/iso/*.sh): where the UEFI VM keeps its files.
# env: CI_VM_DIR (~/.cache/arch-config-ci), VM_SSH_PORT (2223: the cloud-image
#      VM of ci/start-vm.sh uses 2222, so both can run side by side)
dir="${CI_VM_DIR:-$HOME/.cache/arch-config-ci}"
export VM_SSH_PORT="${VM_SSH_PORT:-2223}"
iso_disk="$dir/iso-disk.qcow2"
iso_vars="$dir/OVMF_VARS.fd"
iso_log="$dir/iso-console.log"
export CI_VM_PIDFILE=iso-qemu.pid
# Not under $dir: QEMU refuses unix socket paths of 108 bytes or more, and
# workspace paths (GitHub, scratch dirs) can be that long.
iso_sock="${XDG_RUNTIME_DIR:-/tmp}/arch-config-ci-$VM_SSH_PORT.sock"
# Throwaway secrets of the throwaway VM.
iso_luks_passphrase=ci-luks-passphrase
iso_password=ci
