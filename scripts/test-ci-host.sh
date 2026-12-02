#!/usr/bin/env bash
# The ci host runs everything except secureboot; Freya and Thor keep it.
set -uo pipefail
cd "$(dirname "$0")/../ansible"
tmp="$(mktemp -d)"; trap 'rm -rf "$tmp"' EXIT
fail=0
if ansible-playbook -i inventory setup.yml --list-tasks --limit ci > "$tmp/ci.txt" 2>&1; then
  echo "PASS: ci host lists tasks"
else echo "FAIL: ci host:"; tail -5 "$tmp/ci.txt"; fail=1; fi
# --list-tasks ignores `when:`, so check the gate itself: the role entry is
# conditional and the switch evaluates to false only for ci.
grep -A2 'role: secureboot' setup.yml | grep -q 'when: secureboot_enabled | default(true)' \
  && echo "PASS: secureboot role gated on secureboot_enabled" || { echo "FAIL: secureboot role not gated"; fail=1; }
for h in ci:false ci-uefi:true Freya:true Thor:true; do
  got="$(ansible -i inventory "${h%%:*}" -m ansible.builtin.debug -a 'msg={{ secureboot_enabled | default(true) }}' 2>&1 | grep -o '"msg": [a-zA-Z]*' | awk '{print $2}')"
  [[ "$got" == "${h##*:}" ]] && echo "PASS: ${h%%:*} secureboot_enabled=$got" || { echo "FAIL: ${h%%:*} secureboot_enabled=$got"; fail=1; }
done
for r in desktop chezmoi; do
  grep -q "$r :" "$tmp/ci.txt" && echo "PASS: ci runs $r" || { echo "FAIL: ci misses $r"; fail=1; }
done
exit $fail
