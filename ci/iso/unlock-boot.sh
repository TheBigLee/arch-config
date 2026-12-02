#!/usr/bin/env bash
# Get the installed ISO-test VM through a boot: type the LUKS passphrase when
# the initramfs asks for it on the serial console, then wait until SSH as ci
# answers from the new boot.
#
#   unlock-boot.sh            after ci/start-iso-vm.sh --from-disk
#   unlock-boot.sh --reboot   reboot the running system first
#
# Fails after 5 min without a prompt, or 5 min without SSH, with the tail of
# the serial log.
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
source "$here/iso/env.sh"
fail() { echo "$*" >&2; echo "--- iso-console.log (tail) ---" >&2; tail -c 3000 "$iso_log" | tr -d '\033' >&2; exit 1; }
probe() { timeout 20 "$here/vm-exec.sh" "$@"; }

old=""
# Only prompts written from here on count, not an earlier boot's.
mark=$(( $(stat -c %s "$iso_log" 2>/dev/null || echo 0) + 1 ))
if [[ "${1:-}" == --reboot ]]; then
  old="$(probe cat /proc/sys/kernel/random/boot_id)"
  probe 'sudo systemctl reboot' 2>/dev/null || true
fi

for i in $(seq 150); do
  tail -c +"$mark" "$iso_log" 2>/dev/null | grep -aqi 'passphrase' && break
  [[ $i == 150 ]] && fail "no LUKS passphrase prompt on the serial console after 5 min"
  sleep 2
done
sleep 1 # let the prompt finish drawing before typing
"$here/iso/serial-send.sh" "$iso_luks_passphrase"
echo "LUKS passphrase sent"

for _ in $(seq 60); do
  now="$(probe cat /proc/sys/kernel/random/boot_id 2>/dev/null || true)"
  [[ -n "$now" && "$now" != "$old" ]] && { echo "booted ($now)"; exit 0; }
  sleep 5
done
fail "no SSH as ci after unlocking within 5 min"
