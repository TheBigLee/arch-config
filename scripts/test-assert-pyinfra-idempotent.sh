#!/usr/bin/env bash
# Tests for ci/assert-pyinfra-idempotent.sh against pyinfra results tables.
set -uo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
tmp="$(mktemp -d)"; trap 'rm -rf "$tmp"' EXIT
fail=0
check() { # check <name> <expected-exit> [expected-substring]
  "$here/ci/assert-pyinfra-idempotent.sh" "$tmp/$1" > "$tmp/$1.out" 2>&1; local rc=$?
  if [[ $rc -ne $2 ]]; then echo "FAIL: $1 exit $rc, want $2"; cat "$tmp/$1.out"; fail=1; return; fi
  if [[ -n "${3:-}" ]] && ! grep -qF -- "$3" "$tmp/$1.out"; then
    echo "FAIL: $1 output lacks '$3'"; cat "$tmp/$1.out"; fail=1; return; fi
  echo "PASS: $1"
}
header='    Operation                  Hosts   Success   Error   No Change   '
cat > "$tmp/clean" <<X
--> Starting operation: base | Set hostname
$header
    base | Set hostname        1       -         -       1           
    Grand total                40      -         -       40          
X
cat > "$tmp/changed" <<X
$header
    base | Set hostname        1       1         -       -           
    base | Set timezone        1       -         -       1           
    Grand total                2       1         -       1           
X
cat > "$tmp/error" <<X
$header
    aur | Install AUR          1       -         1       -           
    Grand total                1       -         1       -           
X
printf '%s\n' "$header" '    base | Set hostname        1       -         -       1' > "$tmp/no-total"
cat "$tmp/clean" "$tmp/clean" > "$tmp/two-totals"
sed $'s/Grand total/\e[1mGrand total\e[0m/; s/ - / \e[2m-\e[0m /g' "$tmp/clean" > "$tmp/ansi"
check clean 0
check changed 1 "base | Set hostname"
check error 1 "aur | Install AUR"
check no-total 1 "Grand total"
check two-totals 1 "Grand total"
check ansi 0
grep -q "Set timezone" "$tmp/changed.out" && { echo "FAIL: unchanged op listed"; fail=1; } || echo "PASS: only changed ops listed"
exit $fail
