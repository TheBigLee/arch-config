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
