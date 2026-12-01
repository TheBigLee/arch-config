#!/usr/bin/env bash
# Boot the CI VM (unprivileged QEMU), check it with ci/check-vm.sh, stop it.
set -uo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
trap '"$here/ci/stop-vm.sh"' EXIT
"$here/ci/start-vm.sh" || { echo "FAIL: start-vm.sh failed"; exit 1; }
"$here/ci/check-vm.sh"
