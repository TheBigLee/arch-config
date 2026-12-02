#!/usr/bin/env bash
# Type a line on the ISO VM's serial console (the socket of
# ci/start-iso-vm.sh): <text> followed by Enter, one key at a time. Sent in
# one write, most characters are lost before the initramfs prompt reads them.
set -euo pipefail
source "$(dirname "$0")/env.sh"
[[ $# -eq 1 ]] || { echo "usage: $0 <text>" >&2; exit 2; }
text="$1"
{
  for ((i = 0; i < ${#text}; i++)); do printf '%s' "${text:i:1}"; sleep 0.1; done
  printf '\r'; sleep 0.5
} | socat -u - UNIX-CONNECT:"$iso_sock"
