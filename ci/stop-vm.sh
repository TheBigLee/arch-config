#!/usr/bin/env bash
# Stop the CI VM started by ci/start-vm.sh, if it is running. Safe to repeat.
set -uo pipefail
dir="${CI_VM_DIR:-$HOME/.cache/arch-config-ci}"
pidfile="$dir/qemu.pid"
[[ -f "$pidfile" ]] || exit 0
pid="$(cat "$pidfile")"
# Only kill our own QEMU, never a reused PID.
if [[ -n "$pid" ]] && grep -q qemu-system "/proc/$pid/cmdline" 2>/dev/null; then
  kill "$pid"
  for _ in $(seq 20); do kill -0 "$pid" 2>/dev/null || break; sleep 0.5; done
  kill -0 "$pid" 2>/dev/null && kill -9 "$pid"
fi
rm -f "$pidfile"
