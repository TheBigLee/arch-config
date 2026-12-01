#!/usr/bin/env bash
# Fail unless the Ansible output in <file> has exactly one PLAY RECAP line for
# <host> (default ci) with changed=0 and failed=0. On failure, name the tasks
# that reported "changed".
# usage: ci/assert-idempotent.sh <ansible-output-file> [host]
set -euo pipefail
file="$1"; host="${2:-ci}"

recap="$(sed -n '/^PLAY RECAP/,$p' "$file" | grep -E "^${host}[[:space:]]+:" || true)"
if [[ -z "$recap" ]]; then
  echo "FAIL: no PLAY RECAP for $host (the play did not finish)"
  exit 1
fi
if [[ "$(wc -l <<<"$recap")" -ne 1 ]]; then
  echo "FAIL: more than one PLAY RECAP line for $host:"; echo "$recap"
  exit 1
fi

if grep -qE '(^|[[:space:]])changed=0([[:space:]]|$)' <<<"$recap" \
   && grep -qE '(^|[[:space:]])failed=0([[:space:]]|$)' <<<"$recap"; then
  echo "PASS: second run idempotent: $recap"
  exit 0
fi

echo "FAIL: second run not idempotent: $recap"
echo "Tasks that reported changed:"
awk -v h="$host" '
  /^TASK \[/ { task = $0; sub(/^TASK \[/, "", task); sub(/\] \**$/, "", task) }
  index($0, "changed: [" h "]") == 1 && !seen[task]++ { print "  - " task }
' "$file"
exit 1
