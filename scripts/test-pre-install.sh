#!/usr/bin/env bash
# Tests for pre-install.sh that run without root and without touching disks:
# NEW_HOSTNAME is required (bash's own $HOSTNAME must never be used), and the
# CI hooks (KERNEL_CMDLINE_EXTRA, ROOT_PASSWORD/USER_PASSWORD) keep the
# interactive path when unset.
set -uo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
script="$here/pre-install.sh"
fail=0
pass() { echo "PASS: $*"; }
failed() { echo "FAIL: $*"; fail=1; }

# Unset or empty NEW_HOSTNAME: clear error, before the root check.
for case in unset empty; do
  if [[ $case == unset ]]; then err="$(env -u NEW_HOSTNAME bash "$script" 2>&1 >/dev/null)"; rc=$?
  else err="$(NEW_HOSTNAME='' bash "$script" 2>&1 >/dev/null)"; rc=$?; fi
  if [[ $rc -ne 0 ]] && grep -q NEW_HOSTNAME <<<"$err" && ! grep -q 'as root' <<<"$err"; then
    pass "NEW_HOSTNAME $case: stops first with a clear error"
  else failed "NEW_HOSTNAME $case: rc=$rc, stderr: $err"; fi
done

# The old fallback read bash's own $HOSTNAME (the live ISO's name).
grep -qE '\$\{HOSTNAME:-' "$script" && failed "HOSTNAME fallback still present" || pass "no \${HOSTNAME:- fallback"

# KERNEL_CMDLINE_EXTRA reaches the line that writes /etc/kernel/cmdline.
sed -n '/^cat > \/etc\/kernel\/cmdline/,/^EOF/p' "$script" | grep -q 'KERNEL_CMDLINE_EXTRA' \
  && pass "KERNEL_CMDLINE_EXTRA in /etc/kernel/cmdline" || failed "KERNEL_CMDLINE_EXTRA not in the cmdline"

# Passwords: chpasswd when set, the interactive passwd prompt otherwise.
for v in ROOT_PASSWORD USER_PASSWORD; do
  grep -qE "\\[\\[ -n \"\\\$\\{$v:-\\}\" \\]\\]" "$script" && pass "$v switches to chpasswd" || failed "$v not handled"
done
grep -q 'arch-chroot /mnt passwd$' "$script" && grep -q 'arch-chroot /mnt passwd "\$USERNAME"' "$script" \
  && pass "interactive passwd prompts kept" || failed "interactive passwd prompts gone"
grep -q 'arch-chroot /mnt chpasswd' "$script" && pass "chpasswd used" || failed "no chpasswd"

# efibootmgr --create puts each new entry first in BootOrder, so the entry
# created last is the one the firmware boots: that must be the primary UKI.
fb="$(grep -n -- "--label \"Arch Linux (fallback)\"" "$script" | cut -d: -f1)"
pr="$(grep -n -- "--label \"Arch Linux\" " "$script" | cut -d: -f1)"
[[ -n "$fb" && -n "$pr" && "$fb" -lt "$pr" ]] \
  && pass "primary boot entry created last (boots first)" || failed "fallback entry created after the primary (line $fb vs $pr): firmware boots the fallback"

# The README must not tell anyone to set HOSTNAME (ignored, see above).
grep -nE '(^|[^_A-Z])HOSTNAME=' "$here/README.md" && failed "README still says HOSTNAME=" || pass "README uses NEW_HOSTNAME"

bash -n "$script" && pass "syntax" || failed "syntax"
exit $fail
