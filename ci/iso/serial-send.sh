#!/usr/bin/env bash
# Type a line on the ISO VM's serial console (the socket of
# ci/start-iso-vm.sh): <text> followed by Enter.
set -euo pipefail
source "$(dirname "$0")/env.sh"
[[ $# -eq 1 ]] || { echo "usage: $0 <text>" >&2; exit 2; }
printf '%s\r' "$1" | socat -u - UNIX-CONNECT:"$iso_sock"
