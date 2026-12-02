#!/usr/bin/env bash
# Copy this checkout into the CI VM at ~/arch-config: tracked files, files not
# yet committed (unless ignored) and .git, like a clone of the working tree.
# install.sh then treats it as present, and CONFIG_PULL=0 keeps it from
# pulling GitHub main. Files are overwritten, nothing is deleted.
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
{ git -C "$here" ls-files -z --cached --others --exclude-standard; printf '.git\0'; } \
  | (cd "$here" && while IFS= read -r -d '' f; do [[ -e "$f" ]] && printf '%s\0' "$f"; done) \
  | tar -C "$here" --null -T - -c \
  | "$here/ci/vm-exec.sh" 'mkdir -p ~/arch-config && tar -C ~/arch-config -x'
# In a git worktree .git is a file pointing at a host path, useless in the VM
# (install.sh would then clone GitHub). Make it a repository of its own
# (where git exists: the Arch ISO has none and needs only the files).
"$here/ci/vm-exec.sh" 'cd ~/arch-config && if [[ -f .git ]] && command -v git >/dev/null; then rm .git && git init -q && git add -A && git -c user.name=ci -c user.email=ci@localhost commit -qm "worktree snapshot"; fi'
