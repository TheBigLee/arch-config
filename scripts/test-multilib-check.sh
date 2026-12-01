#!/usr/bin/env bash
# ansible/tasks/assert-multilib.yml must fail when pacman.conf has no active
# [multilib] (the enable task silently matches nothing then) and pass when it
# has one, in normal and check mode. Runs locally against temp files, no sudo.
set -uo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
tmp="$(mktemp -d)"; trap 'rm -rf "$tmp"' EXIT
printf '[options]\nArchitecture = auto\n[core]\nServer = file:///x\n' > "$tmp/no-multilib.conf"
printf '[options]\nArchitecture = auto\n[core]\nServer = file:///x\n[multilib]\nServer = file:///x\n' > "$tmp/multilib.conf"
cat > "$tmp/play.yml" <<X
- hosts: localhost
  gather_facts: false
  tasks:
    - ansible.builtin.import_tasks: $here/ansible/tasks/assert-multilib.yml
X
fail=0
check() { # check <conf> <want-rc: 0 pass, 2 fail> [extra ansible-playbook args]
  ansible-playbook -i localhost, -c local "$tmp/play.yml" -e "pacman_conf=$tmp/$1" "${@:3}" > "$tmp/out" 2>&1; local rc=$?
  if [[ $2 == 0 && $rc == 0 ]] || [[ $2 != 0 && $rc != 0 ]] && { [[ $2 == 0 ]] || grep -q 'multilib repository is not enabled' "$tmp/out"; }; then
    echo "PASS: $1 ${*:3} (rc=$rc)"
  else echo "FAIL: $1 rc=$rc"; tail -5 "$tmp/out"; fail=1; fi
}
check multilib.conf 0
check no-multilib.conf 2
# --check (dry run) must give the same answer: the read-only pacman-conf call
# has to run in check mode too, or the assert sees no repos at all.
check multilib.conf 0 --check
check no-multilib.conf 2 --check
exit $fail
