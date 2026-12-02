#!/usr/bin/env bash
# Static checks on ci/iso-install.sh's failure path: QEMU's user networking
# accepts TCP while the guest is down and ssh then waits forever, so every
# SSH call in on_failure needs a hard timeout (else a failed boot hangs the
# job until the workflow timeout).
set -uo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
fail=0
body="$(sed -n '/^on_failure() {/,/^}/p' "$here/ci/iso-install.sh")"
[[ -n "$body" ]] || { echo "FAIL: no on_failure in ci/iso-install.sh"; exit 1; }
unguarded="$(grep -E 'vm-exec\.sh|(^|[^_a-z])vm ' <<<"$body" | grep -v 'timeout ' || true)"
[[ -z "$unguarded" ]] && echo "PASS: SSH calls in on_failure have a timeout" \
  || { echo "FAIL: SSH without timeout in on_failure:"; echo "$unguarded"; fail=1; }
exit $fail
