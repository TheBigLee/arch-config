#!/usr/bin/env bash
# Run a command as user ci in the CI VM over SSH, in a login shell; stdin is
# passed through and the remote exit code returned. One argument is run as a
# shell string, several are quoted as words.
# env: CI_VM_DIR, VM_SSH_PORT (as for ci/start-vm.sh), VM_USER (default ci;
#      root on the live ISO of ci/iso-install.sh)
set -euo pipefail
dir="${CI_VM_DIR:-$HOME/.cache/arch-config-ci}"
port="${VM_SSH_PORT:-2222}"
user="${VM_USER:-ci}"
if [[ $# -eq 1 ]]; then cmd="$1"; else cmd="$(printf '%q ' "$@")"; fi
# SSH without a TTY leaves TERM unset; a real install runs from a console,
# and some package test suites (kubecolor's) depend on it.
cmd="export TERM=linux; $cmd"
# -F /dev/null and IdentityAgent=none: use only the throwaway VM key, never the
# user's ssh config or agent (an agent that asks to confirm would hang here).
exec ssh -q -F /dev/null -i "$dir/id_ed25519" -o IdentitiesOnly=yes -o IdentityAgent=none \
  -p "$port" -o BatchMode=yes -o ConnectTimeout=5 \
  -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR \
  "$user@127.0.0.1" "bash -lc $(printf '%q' "$cmd")"
