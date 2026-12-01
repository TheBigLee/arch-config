#!/usr/bin/env bash
# The fresh-install test: boot the CI VM, copy this checkout into it, run
# install.sh twice as user ci with PROVISIONER=pyinfra, and require the second
# run to be idempotent. (Ansible stays the default on real hosts; CI checks
# it with the syntax check and script tests.)
# Safe to run locally (unprivileged QEMU, see ci/start-vm.sh).
# env: CI_LOG_DIR (default ./ci-logs), plus the ci/start-vm.sh settings
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
dir="${CI_VM_DIR:-$HOME/.cache/arch-config-ci}"
logs="${CI_LOG_DIR:-$here/ci-logs}"
mkdir -p "$logs"
vm() { "$here/ci/vm-exec.sh" "$@"; }

on_failure() {
  echo "::group::VM journal (last 200 lines)"
  vm 'sudo journalctl -b --no-pager | tail -200' 2>/dev/null || true
  echo "::endgroup::"
  echo "::group::VM console (last 60 lines)"
  tail -60 "$dir/console.log" 2>/dev/null || true
  echo "::endgroup::"
}
trap on_failure ERR
trap '"$here/ci/stop-vm.sh"; cp "$dir/console.log" "$logs/" 2>/dev/null || true' EXIT

"$here/ci/start-vm.sh"
"$here/ci/check-vm.sh"

"$here/ci/sync-repo.sh"

for run in 1 2; do
  # Run 2 must see the same repos as run 1, or packages released in between
  # would show up as changes.
  [[ $run == 2 ]] && "$here/ci/freeze-repos.sh"
  echo "::group::install.sh run $run"
  vm 'PROVISIONER=pyinfra CONFIG_PULL=0 ./arch-config/install.sh' 2>&1 | tee "$logs/run$run.log"
  echo "::endgroup::"
done

"$here/ci/assert-pyinfra-idempotent.sh" "$logs/run2.log"

# t3-code must listen on 127.0.0.1 only (tailnet access goes through
# tailscale serve). It can take a few seconds to bind after the run.
for _ in $(seq 30); do
  listen="$(vm 'ss -tlnH "sport = :3773"' | awk '{print $4}' | sort -u)"
  [[ -n "$listen" ]] && break
  sleep 2
done
if [[ "$listen" == "127.0.0.1:3773" ]]; then echo "PASS: t3-code listens on 127.0.0.1:3773 only"
else echo "FAIL: t3-code listen addresses: ${listen:-none}"; exit 1; fi

# Tests that need an Arch system with Ansible (now installed in the VM).
vm 'cd ~/arch-config && scripts/test-multilib-check.sh'
