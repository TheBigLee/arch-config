#!/usr/bin/env bash
# Tests for install.sh: sourcing runs nothing, the sudo prompt is skipped when
# sudo needs no password, and CONFIG_PULL=0 skips the pull of an existing repo.
set -uo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
tmp="$(mktemp -d)"; trap 'rm -rf "$tmp"' EXIT
fail=0
pass() { echo "PASS: $*"; }
failed() { echo "FAIL: $*"; fail=1; }

mkdir -p "$tmp/bin" "$tmp/config/.git" "$tmp/config/ansible" "$tmp/config/pyinfra"
for c in git ansible-playbook paru pacman makepkg uv chezmoi; do
  printf '#!/bin/sh\necho "%s $*" >> "$STUB_LOG"\n' "$c" > "$tmp/bin/$c"
done
# STUB_SUDO_RC: exit code of the non-interactive probes (sudo -n / -kn true).
# STUB_SUDO_CACHED=1: credentials cached on this terminal, so a plain
# `sudo -n true` succeeds even though Ansible's workers would need a password.
cat > "$tmp/bin/sudo" <<'X'
#!/bin/sh
echo "sudo $*" >> "$STUB_LOG"
[ "$1 $2" = "-n true" ] && [ "${STUB_SUDO_CACHED:-0}" = 1 ] && exit 0
# Non-interactive probes fail without NOPASSWD; other commands would prompt.
case "$1" in -n|-kn) exit "${STUB_SUDO_RC:-0}" ;; esac
exit 0
X
chmod +x "$tmp/bin/"*

# Each case runs in its own bash so sourcing state does not leak between cases.
run() { # run <sudo-rc> <bash snippet>
  : > "$tmp/log"
  STUB_LOG="$tmp/log" STUB_SUDO_RC="$1" PATH="$tmp/bin:$PATH" CONFIG_DIR="$tmp/config" \
    bash -c "source '$here/install.sh' && $2" > "$tmp/out" 2>&1
}

run 0 'true'
[[ ! -s "$tmp/log" && ! -s "$tmp/out" ]] && pass "sourcing runs nothing" \
  || { failed "sourcing ran something:"; cat "$tmp/log" "$tmp/out"; }

run 0 'run_ansible'
if grep -q '^ansible-playbook' "$tmp/log" && ! grep -q -- '--ask-become-pass' "$tmp/log"; then
  pass "passwordless sudo: no --ask-become-pass"
else failed "passwordless sudo:"; cat "$tmp/log"; fi

run 1 'run_ansible'
grep -q -- '^ansible-playbook.*--ask-become-pass' "$tmp/log" && pass "password sudo: --ask-become-pass" \
  || { failed "password sudo:"; cat "$tmp/log"; }

# Cached credentials (install.sh ran sudo earlier) must not drop the prompt:
# Ansible workers run without the terminal, so the cache does not reach them.
: > "$tmp/log"
STUB_LOG="$tmp/log" STUB_SUDO_RC=1 STUB_SUDO_CACHED=1 PATH="$tmp/bin:$PATH" CONFIG_DIR="$tmp/config" \
  bash -c "source '$here/install.sh' && run_ansible" > "$tmp/out" 2>&1
grep -q -- '^ansible-playbook.*--ask-become-pass' "$tmp/log" && pass "cached sudo credentials: still --ask-become-pass" \
  || { failed "cached sudo credentials dropped --ask-become-pass:"; cat "$tmp/log"; }

run 0 'CONFIG_PULL=0 clone_config'
! grep -q '^git .*pull' "$tmp/log" && pass "CONFIG_PULL=0 skips pull" \
  || { failed "CONFIG_PULL=0 pulled:"; cat "$tmp/log"; }

run 0 'clone_config'
grep -q '^git .*pull' "$tmp/log" && pass "default pulls" || { failed "default did not pull:"; cat "$tmp/log"; }

run 0 'run_pyinfra'
if grep -q '^uv run pyinfra -y inventory.py run.py' "$tmp/log" && ! grep -q -- '--use-sudo-password' "$tmp/log"; then
  pass "pyinfra, passwordless sudo: no --use-sudo-password"
else failed "pyinfra, passwordless sudo:"; cat "$tmp/log"; fi

run 1 'run_pyinfra'
grep -q -- '^uv run pyinfra -y inventory.py run.py --use-sudo-password' "$tmp/log" \
  && pass "pyinfra, password sudo: --use-sudo-password" \
  || { failed "pyinfra, password sudo:"; cat "$tmp/log"; }

run 0 'PROVISIONER=bogus main'; rc=$?
if [[ $rc -ne 0 ]] && grep -q 'Unknown PROVISIONER: bogus (use pyinfra or ansible)' "$tmp/out" \
  && ! grep -qE '^(pacman|git|uv|sudo pacman)' "$tmp/log"; then
  pass "unknown PROVISIONER fails before any bootstrap step"
else failed "unknown PROVISIONER (rc=$rc):"; cat "$tmp/out" "$tmp/log"; fi

run 0 'main'
if grep -q '^uv run pyinfra' "$tmp/log" && ! grep -q '^ansible-playbook' "$tmp/log"; then
  pass "default PROVISIONER runs pyinfra only"
else failed "default PROVISIONER:"; cat "$tmp/log"; fi

run 0 'PROVISIONER=ansible main'
if grep -q '^ansible-playbook' "$tmp/log" && ! grep -q '^uv run' "$tmp/log"; then
  pass "PROVISIONER=ansible runs Ansible only"
else failed "PROVISIONER=ansible main:"; cat "$tmp/log"; fi

exit $fail
