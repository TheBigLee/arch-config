#!/usr/bin/env bash
# Freeze the CI VM's package repos at their current state: copy every synced
# database into a local file:// repo and point pacman at it. Later syncs then
# see exactly what the last sync saw, so the second install.sh run cannot pick
# up packages released in between. Runs in the VM via ci/vm-exec.sh.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
"$here/vm-exec.sh" 'sudo sh -euc '"'"'
  for db in /var/lib/pacman/sync/*.db; do
    repo=$(basename "$db" .db)
    mkdir -p "/srv/ci-repo/$repo/os/x86_64"
    cp "$db" "/srv/ci-repo/$repo/os/x86_64/$repo.db"
  done
  echo "Server = file:///srv/ci-repo/\$repo/os/\$arch" > /etc/pacman.d/mirrorlist
'"'"
