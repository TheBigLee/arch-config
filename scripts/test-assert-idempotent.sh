#!/usr/bin/env bash
# Tests for ci/assert-idempotent.sh against small Ansible output fixtures.
set -uo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
tmp="$(mktemp -d)"; trap 'rm -rf "$tmp"' EXIT
fail=0
check() { # check <name> <expected-exit> [expected-substring]
  "$here/ci/assert-idempotent.sh" "$tmp/$1" ci > "$tmp/$1.out" 2>&1; local rc=$?
  if [[ $rc -ne $2 ]]; then echo "FAIL: $1 exit $rc, want $2"; cat "$tmp/$1.out"; fail=1; return; fi
  if [[ -n "${3:-}" ]] && ! grep -qF -- "$3" "$tmp/$1.out"; then
    echo "FAIL: $1 output lacks '$3'"; cat "$tmp/$1.out"; fail=1; return; fi
  echo "PASS: $1"
}
cat > "$tmp/clean" <<'X'
TASK [base : Install pacman packages] ******
ok: [ci]
PLAY RECAP *********************************
ci                         : ok=60   changed=0    unreachable=0    failed=0    skipped=5    rescued=0    ignored=0
X
cat > "$tmp/changed" <<'X'
TASK [base : Install pacman packages] ******
ok: [ci]
TASK [desktop : Set GTK, icon, cursor and font settings] ******
changed: [ci] => (item=gtk-theme)
TASK [services : Enable and start systemd services] ******
changed: [ci] => (item=sshd)
PLAY RECAP *********************************
ci                         : ok=60   changed=2    unreachable=0    failed=0    skipped=5    rescued=0    ignored=0
X
cat > "$tmp/failed" <<'X'
PLAY RECAP *********************************
ci                         : ok=10   changed=0    unreachable=0    failed=1    skipped=0    rescued=0    ignored=0
X
cat > "$tmp/no-recap" <<'X'
TASK [base : Install pacman packages] ******
fatal: [ci]: FAILED! => {"msg": "boom"}
X
cat > "$tmp/other-host" <<'X'
PLAY RECAP *********************************
Freya                      : ok=60   changed=0    unreachable=0    failed=0    skipped=5    rescued=0    ignored=0
X
check clean 0
check changed 1 "Set GTK, icon, cursor and font settings"
check failed 1
check no-recap 1 "no PLAY RECAP for ci"
check other-host 1
exit $fail
