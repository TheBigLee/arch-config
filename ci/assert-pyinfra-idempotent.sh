#!/usr/bin/env bash
# Fail unless the pyinfra results table in <log> shows no changed and no
# failed operation: the "Grand total" row must have "-" under Success
# (pyinfra counts a changed operation as a success) and under Error.
# On failure, print the operations that changed or failed.
set -uo pipefail
log="${1:?usage: assert-pyinfra-idempotent.sh <log>}"
clean="$(sed 's/\x1b\[[0-9;]*m//g' "$log")"
totals="$(grep -cE '^\s*Grand total\s' <<<"$clean")"
if [[ "$totals" -ne 1 ]]; then
  echo "FAIL: expected exactly one 'Grand total' row in $log, found $totals"
  exit 1
fi
# Columns from the right: Hosts Success Error No-Change.
read -r success error < <(grep -E '^\s*Grand total\s' <<<"$clean" | awk '{print $(NF-2), $(NF-1)}')
if [[ "$success" == "-" && "$error" == "-" ]]; then
  echo "PASS: no operation changed or failed"
  exit 0
fi
echo "FAIL: second run changed or failed (success=$success error=$error). Operations:"
awk '/^\s*Operation\s+Hosts\s+Success/ {t=1; next}
     t && !/Grand total/ && NF >= 5 && ($(NF-2) != "-" || $(NF-1) != "-") {print}' <<<"$clean"
exit 1
