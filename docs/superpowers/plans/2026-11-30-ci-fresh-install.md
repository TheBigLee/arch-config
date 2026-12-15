# CI Fresh-Install Test Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every push, PR, weekly schedule and manual dispatch runs `install.sh` twice on a clean Arch container with systemd. The second run must report `changed=0 failed=0`.

**Architecture:**
- Shell scripts under `ci/` start a privileged `archlinux:latest` container with systemd as PID 1 and prepare it like `pre-install.sh` leaves a machine.
- The scripts then run the real `install.sh` as user `ci` twice and check the second play recap.
- A new `ci` inventory host with `host_vars/ci.yml` carries the only CI differences, as named switches.
- A GitHub Actions workflow calls the scripts. The same scripts run locally with Docker.

**Tech Stack:** Bash, Docker, Ansible (ansible-core 2.22), GitHub Actions.

**Spec:** `docs/superpowers/specs/2026-11-30-ci-fresh-install-design.md`

## Global Constraints

- Every CI difference is a named variable in `ansible/host_vars/ci.yml` whose default keeps today's behaviour, with a one-line reason next to it. There are no other CI branches in roles.
- Freya and Thor behaviour stays unchanged. Their `--list-tasks` output must be identical before and after each task.
- CI runs the real `install.sh`, not a copy of its steps.
- Pass criteria: run 1 succeeds, and run 2 succeeds with a `ci` recap of `changed=0` and `failed=0`.
- Triggers: `push` (all branches), `pull_request`, weekly `schedule`, `workflow_dispatch`.
- Retries are only allowed around network downloads, never around assertions.
- Repo rules:
  - Work on branch `ci-fresh-install`.
  - Commits use `git commit -s` plus `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`, and are GPG-signed.
  - Stage files by explicit path. Never commit anything under `docs/`.
  - Ask the user before every push.

## Review Focus

1. **Package updates between run 1 and run 2:** the `-Syu` pre_task reports changed whenever the mirror moved during the ~20 min run, so run 2 would flake. Expected: CI pins pacman to an Arch Linux Archive date (yesterday, UTC), so both runs see the same repos. Pinned in Task 4 (test `pinned mirror`).
2. **The play aborts before the recap:** a crash or `--syntax` error prints no `PLAY RECAP`. Expected: the assertion fails, never passes on a missing line. Pinned in Task 3 (fixture `no-recap`).
3. **Freya/Thor regressions from new switches:** a gating `when:` typo could silently drop a role on the real hosts. Expected: their task lists are byte-identical. Pinned in Task 2.
4. **User services and gsettings without a session bus:** expected to work as they do on a real machine, through a lingering `ci` user session. Pinned in Task 4 (test `user bus`).
5. **Runner disk full during package install:** expected to be visible as a clear failure, not a hang. The workflow frees space and prints `df -h` before and after (Task 5).

---

### Task 1: install.sh: passwordless sudo and `CONFIG_PULL=0`

**Files:**
- Modify: `install.sh`:
  - `clone_config` (about line 52)
  - `run_ansible` (about line 61)
  - the last line `main "$@"`
- Create: `scripts/test-install-sh.sh`

**Interfaces:**
- Produces:
  - `install.sh` can be sourced without running anything: `main` runs only when executed directly.
  - `run_ansible` adds `--ask-become-pass` only when `sudo -n true` fails.
  - `clone_config` skips `git pull` when `CONFIG_PULL=0` and the repo exists.
  - Defaults are unchanged.

- [ ] **Step 1: Write the failing test** in `scripts/test-install-sh.sh`.
  - The test sources `install.sh` with a stub dir first in PATH.
  - Stubs: `sudo` exits with `$STUB_SUDO_RC`. `git`, `ansible-playbook` and `cat` (for `/etc/hostname`) append `"$0 $*"` to `$STUB_LOG`.
  - Checks:
    - `run_ansible` with `STUB_SUDO_RC=0`: the log line for `ansible-playbook` does not contain `--ask-become-pass`.
    - `run_ansible` with `STUB_SUDO_RC=1`: the log line contains `--ask-become-pass`.
    - `clone_config` with `CONFIG_DIR` pointing at a temp dir that contains `.git`, and `CONFIG_PULL=0`: no `git pull` in the log.
    - The same, but with `CONFIG_PULL` unset: `git pull` is in the log.
    - Sourcing `install.sh` produces no output and calls no stub (main did not run).
- [ ] **Step 2: Run it and watch it fail.** Run `scripts/test-install-sh.sh`. Expected: FAIL. Sourcing runs `main`, and `require_non_root` or the stubs show calls.
- [ ] **Step 3: Implement.**
  - Guard `main "$@"` with `[[ "${BASH_SOURCE[0]}" == "$0" ]]`.
  - In `run_ansible`: `sudo -n true 2>/dev/null` decides whether to append `--ask-become-pass`.
  - In `clone_config`: `[[ "${CONFIG_PULL:-1}" == 0 ]]` skips the pull with an `info` line.
  - `CONFIG_DIR` keeps its default but may be overridden from the environment (`CONFIG_DIR="${CONFIG_DIR:-$HOME/arch-config}"`).
- [ ] **Step 4: Run it.** `scripts/test-install-sh.sh`. Expected: all PASS, exit 0. Also `bash -n install.sh`.
- [ ] **Step 5: Commit.** Commit `install.sh` and `scripts/test-install-sh.sh` with the message "install.sh: skip sudo prompt when sudo needs no password; CONFIG_PULL=0".

### Task 2: `ci` host and the `secureboot_enabled` switch

**Files:**
- Modify:
  - `ansible/inventory`: add group `[ci]` with `ci ansible_connection=local`.
  - `ansible/setup.yml`: the secureboot role entry.
- Create:
  - `ansible/host_vars/ci.yml`
  - `scripts/test-ci-host.sh`

**Interfaces:**
- Produces:
  - Inventory host `ci`.
  - Variable `secureboot_enabled` (default `true`, via `| default(true)`).
  - `host_vars/ci.yml`, the single home of CI switches. Later tasks append to it.

- [ ] **Step 1: Snapshot the real hosts.** Save `ansible-playbook -i inventory setup.yml --list-tasks --limit Freya` and the same for Thor to `$scratch/before-{Freya,Thor}.txt`, before any change.
- [ ] **Step 2: Write the failing test** in `scripts/test-ci-host.sh`. Checks:
  - `--list-tasks --limit ci` exits 0.
  - Its output contains no `secureboot :` task.
  - Its output contains `desktop :` and `chezmoi :` tasks.
  - `--list-tasks --limit Freya` and `--limit Thor` are byte-identical to the snapshots, whose paths come in through env `BEFORE_DIR`.
- [ ] **Step 3: Run it and watch it fail.** Expected: FAIL, because host `ci` is not in the inventory.
- [ ] **Step 4: Implement.**
  - Inventory group: `[ci]` with `ci ansible_connection=local`.
  - `setup.yml`: change the secureboot entry to the `paperless_ai` form, with `when: secureboot_enabled | default(true)`.
  - `host_vars/ci.yml`:
    - `hostname: ci`, `timezone: UTC`
    - empty `extra_pacman_packages`, `extra_aur_packages` and `extra_services_enable`
    - `secureboot_enabled: false  # no EFI variables in a container`
- [ ] **Step 5: Run it.** `BEFORE_DIR=$scratch scripts/test-ci-host.sh`. Expected: all PASS. Also run `ansible-playbook -i inventory setup.yml --syntax-check`.
- [ ] **Step 6: Commit.** Commit the inventory, `setup.yml`, `ci.yml` and the test with the message "Add ci host; gate secureboot role on secureboot_enabled".

### Task 3: Idempotence assertion

**Files:**
- Create:
  - `ci/assert-idempotent.sh`
  - `scripts/test-assert-idempotent.sh`
  - fixtures inline in the test, built with heredocs

**Interfaces:**
- Produces: `ci/assert-idempotent.sh <ansible-output-file> [host]`.
  - `host` defaults to `ci`.
  - Exit 0 only if exactly one `PLAY RECAP` line for that host exists and it shows `changed=0` and `failed=0`.
  - Otherwise exit 1, printing the recap line (or "no PLAY RECAP for <host>") and the names of tasks reported `changed:`. Task headers look like `TASK [role : name]`.

- [ ] **Step 1: Write the failing test** in `scripts/test-assert-idempotent.sh`. Fixtures and expected exits:
  - `clean`: recap `ci : ok=60 changed=0 unreachable=0 failed=0 skipped=5`. Expect exit 0.
  - `changed`: a recap with `changed=2`, plus `TASK [desktop : Set GTK, icon, cursor and font settings]` followed by `changed: [ci]`. Expect exit 1, with output containing `Set GTK, icon, cursor and font settings`.
  - `failed`: `changed=0 failed=1`. Expect exit 1.
  - `no-recap`: output with tasks but no `PLAY RECAP`. Expect exit 1, with `no PLAY RECAP for ci` in the output.
  - `other-host`: only a recap for `Freya`. Expect exit 1.
- [ ] **Step 2: Run it and watch it fail.** Expected: FAIL, because `ci/assert-idempotent.sh` doesn't exist yet.
- [ ] **Step 3: Implement** `ci/assert-idempotent.sh`. Plain bash with grep/awk, no dependencies beyond coreutils.
- [ ] **Step 4: Run it.** Expected: 5/5 PASS.
- [ ] **Step 5: Commit** both files with the message "ci: assert second run is idempotent from the play recap".

### Task 4: Container start and machine prep

**Files:**
- Create:
  - `ci/start-container.sh`
  - `ci/exec-as-ci.sh`
  - `scripts/test-ci-container.sh`

**Interfaces:**
- Produces:
  - `ci/start-container.sh <name>` starts a detached container `<name>`:
    - `archlinux:latest`, `--hostname ci`, `--privileged`, `--cgroupns=host`, `-v /sys/fs/cgroup:/sys/fs/cgroup:rw`, `--tmpfs /run --tmpfs /tmp`, command `/usr/lib/systemd/systemd`.
    - It waits until `systemctl is-system-running --wait` returns `running` or `degraded`.
    - It pins `/etc/pacman.d/mirrorlist` to `Server = https://archive.archlinux.org/repos/<YYYY/MM/DD>/$repo/os/$arch`, where the date is yesterday in UTC, or `$ARCH_ARCHIVE_DATE` if set.
    - It installs `sudo`, `git` and `base-devel`.
    - It creates user `ci` (in group `wheel`) with `/etc/sudoers.d/10-ci` set to `ci ALL=(ALL) NOPASSWD: ALL`.
    - It runs `loginctl enable-linger ci` and waits for `/run/user/$(id -u ci)/bus`.
  - `ci/exec-as-ci.sh <name> <cmd...>` runs `cmd` as `ci` inside the container. It uses a login shell with `XDG_RUNTIME_DIR=/run/user/<uid>` and `DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/<uid>/bus`, and `HOME=/home/ci`.

- [ ] **Step 1: Write the failing test** in `scripts/test-ci-container.sh`. It starts container `arch-ci-test`, always removes it on exit, and checks:
  - `systemctl is-system-running` prints `running` or `degraded` (test `systemd`).
  - `ci/exec-as-ci.sh arch-ci-test sudo -n true` exits 0 (test `sudo`).
  - `ci/exec-as-ci.sh arch-ci-test systemctl --user is-system-running` does not fail with "Failed to connect to bus" (test `user bus`).
  - `ci/exec-as-ci.sh arch-ci-test hostname` prints `ci` (test `hostname`).
  - `grep -c archive.archlinux.org /etc/pacman.d/mirrorlist` is 1 (test `pinned mirror`).
  - Two `pacman -Sy` calls separated by a no-op: `pacman -Qu` output is identical between them (test `pinned mirror`).
- [ ] **Step 2: Run it and watch it fail.** Expected: FAIL, because the scripts don't exist yet.
- [ ] **Step 3: Implement** both scripts.
  - Package installs are wrapped in a retry helper with 3 tries and backoff. This is the only allowed retry.
- [ ] **Step 4: Run it.** Expected: all PASS locally with Docker.
- [ ] **Step 5: Commit** the 3 files with the message "ci: systemd Arch container with lingering ci user and pinned mirror".

### Task 5: Run script and GitHub workflow

**Files:**
- Create:
  - `ci/fresh-install.sh`
  - `.github/workflows/fresh-install.yml`

**Interfaces:**
- Consumes:
  - `ci/start-container.sh`, `ci/exec-as-ci.sh`, `ci/assert-idempotent.sh`
  - `install.sh` `CONFIG_PULL=0` and `CONFIG_DIR`
- Produces: `ci/fresh-install.sh [name]`, the whole test, the same locally and in CI:
  1. Start the container.
  2. Copy the tracked files of the working tree (`git ls-files -z | tar --null -T - -c | docker exec -i … tar -x`) into `/home/ci/arch-config`, owned by `ci`. Then run `git init -q` there: `clone_config` clones from GitHub unless `$CONFIG_DIR/.git` exists, and `CONFIG_PULL=0` then skips the pull, so the copied commit is what gets tested.
  3. Run 1: `CONFIG_PULL=0 ./install.sh`, with output teed to `run1.log`. It must exit 0.
  4. Run 2: the same, teed to `run2.log`. It must exit 0.
  5. `ci/assert-idempotent.sh run2.log ci`.
  6. On any failure: print `journalctl -b --no-pager | tail -200` from the container, then exit non-zero.
  - Logs go to `$CI_LOG_DIR`, which defaults to `./ci-logs`.

- [ ] **Step 1: Write the workflow** `.github/workflows/fresh-install.yml`:
  - Triggers: `on: push` (all branches), `pull_request`, `schedule: cron: '17 3 * * 1'` (weekly, Monday 03:17 UTC), `workflow_dispatch`.
  - `permissions: contents: read`, and `concurrency` per ref with `cancel-in-progress: true`.
  - Job `syntax` on `ubuntu-latest`: `pipx install ansible-core` (or `pip`), `ansible-galaxy collection install community.general`, then `cd ansible && ansible-playbook -i inventory setup.yml --syntax-check`.
  - Job `fresh-install` on `ubuntu-latest`, `timeout-minutes: 120`:
    - checkout
    - free disk space: remove `/usr/share/dotnet`, `/usr/local/lib/android`, `/opt/ghc`; `df -h` before and after
    - `ci/fresh-install.sh`
    - upload `ci-logs/` as an artifact `if: always()`
  - Pin actions by full commit SHA with a version comment.
- [ ] **Step 2: Lint the workflow.** Run `docker run --rm -v "$PWD:/repo" -w /repo rhysd/actionlint:latest`. Expected: no findings. Fix and re-run until clean.
- [ ] **Step 3: Write** `ci/fresh-install.sh` per the Interfaces block. `bash -n` must be clean.
- [ ] **Step 4: Commit** both files with the message "ci: fresh-install workflow (run install.sh twice, assert idempotent)".

### Task 6: First full run and fixing findings

**Files:**
- Modify as findings require:
  - roles, for real fresh-install bugs
  - `ansible/host_vars/ci.yml`, for container quirks, each a named switch with a reason and a `| default(<real behaviour>)` in the role

**Interfaces:**
- Consumes: everything above.
- Produces: a green `ci/fresh-install.sh` locally and on GitHub.

- [ ] **Step 1: Run locally.** `ci/fresh-install.sh arch-ci-local` (about 20–40 min). Expected: either green, or a failure that names a task.
- [ ] **Step 2: Triage each failure.**
  - A real fresh-install bug: fix it in the role. Write a small test first where one fits, as Task 3 does.
  - A container quirk (likely bind-mounted `/etc/hostname` or `/etc/hosts`, or a unit that cannot start in a container): add a named switch with `| default(<real behaviour>)` in the role and the value plus a reason in `ci.yml`. Prefer making the container more machine-like (Task 4) over a switch.
  - Every switch or fix gets a ledger `Ruling:` line.
  - After each fix, re-run `scripts/test-ci-host.sh` (Freya and Thor task lists unchanged) and repeat Step 1.
- [ ] **Step 3: Commit each fix separately,** with a message naming the bug or the quirk.
- [ ] **Step 4: Ask the user to push** branch `ci-fresh-install`. Watch the run with `gh run watch`. Expected: both jobs green, and the `fresh-install` log ends with the assertion PASS.
- [ ] **Step 5: README.** Add a short "CI" section to `README.md`:
  - what the workflow tests, and its triggers
  - how to run it locally (`ci/fresh-install.sh`)
  - that `host_vars/ci.yml` is the only place for CI differences
  Commit it.

---

## Revision 2026-11-30: VM instead of container

The container approach was dropped (see the spec, "Approaches considered").
Tasks 1–3 stand as built. The container parts of Tasks 4–5 (`ci/start-container.sh`, `ci/exec-as-ci.sh`, `scripts/test-ci-container.sh`, `scripts/test-ci-guard.sh`) are replaced by Tasks 4V–5V below. Task 6 stays the same, with "VM" for "container".

Local runs are allowed: QEMU runs unprivileged with user-mode networking, touches nothing on the host, and only uses `$CI_VM_DIR` (default `~/.cache/arch-config-ci`).

### Task 4V: VM start, exec and stop

**Files:**
- Create:
  - `ci/vm/user-data.tmpl`
  - `ci/start-vm.sh`
  - `ci/vm-exec.sh`
  - `ci/stop-vm.sh`
  - `scripts/test-ci-vm.sh`
- Delete:
  - `ci/start-container.sh`
  - `ci/exec-as-ci.sh`
  - `scripts/test-ci-container.sh`
  - `scripts/test-ci-guard.sh`

**Interfaces:**
- Produces:
  - `ci/start-vm.sh`. Env: `CI_VM_DIR`, `VM_SSH_PORT` (default 2222), `VM_MEM` (default 8G), `VM_CPUS` (default `nproc`, at most 4), `VM_DISK` (default 40G), `ARCH_ARCHIVE_DATE` (default yesterday in UTC, `YYYY/MM/DD`). It:
    1. Downloads `Arch-Linux-x86_64-cloudimg.qcow2` and its `.SHA256` from `https://geo.mirror.pkgbuild.com/images/latest/` into `$CI_VM_DIR/cache`, keeping the image if its checksum still matches.
    2. Makes a fresh overlay `$CI_VM_DIR/disk.qcow2` (backing file: the image), resized to `$VM_DISK`.
    3. Makes a fresh ed25519 key `$CI_VM_DIR/id_ed25519`.
    4. Makes the `cidata` seed ISO from `ci/vm/user-data.tmpl` (placeholders `@SSH_PUBKEY@`, `@ARCHIVE_DATE@`) plus a `meta-data` with `local-hostname: ci`.
    5. Starts `qemu-system-x86_64 -enable-kvm -cpu host` daemonized with the pidfile `$CI_VM_DIR/qemu.pid`, the serial console logged to `$CI_VM_DIR/console.log`, and `-netdev user,hostfwd=tcp:127.0.0.1:$VM_SSH_PORT-:22`.
    6. Waits up to 5 min for SSH, then for `cloud-init status --wait`.
    7. Exits non-zero, with the tail of `console.log`, on timeout.
  - `ci/vm/user-data.tmpl` (cloud-config):
    - hostname `ci`
    - user `ci` with groups `wheel`, `sudo: ALL=(ALL) NOPASSWD:ALL`, shell `/bin/bash`, the SSH key
    - `write_files`: `/etc/pacman.d/mirrorlist` = `Server = https://archive.archlinux.org/repos/@ARCHIVE_DATE@/$repo/os/$arch`
    - `runcmd`: `loginctl enable-linger ci`
    - the root filesystem grows to the disk (`growpart` + `resize_rootfs`)
  - `ci/vm-exec.sh <cmd...>` runs `cmd` as `ci` over SSH, in a login shell. It passes stdin through, uses the key, `StrictHostKeyChecking=no`, `UserKnownHostsFile=/dev/null`, and `LogLevel=ERROR`, and returns the remote exit code.
  - `ci/stop-vm.sh` kills the QEMU from the pidfile if it is running. It is safe to call twice.

- [ ] **Step 1: Write the failing test** in `scripts/test-ci-vm.sh`. It starts the VM, always stops it on exit, and checks:
  - `systemctl is-system-running` is `running` or `degraded` (`systemd`)
  - `sudo -n true` (`sudo`)
  - `systemctl --user is-system-running` has no "Failed to connect to bus" (`user bus`)
  - `uname -n` is `ci` (`hostname`)
  - the mirrorlist has exactly one `archive.archlinux.org/repos/` server, and `pacman -Qu` is the same after two `pacman -Sy` (`pinned mirror`)
  - an executable created with `mktemp` runs (`/tmp exec`)
  - `grep '^#\[multilib\]' /etc/pacman.conf` (`stock pacman.conf`)
  - `/etc/hosts` is not a mountpoint (`plain /etc/hosts`)
  - `df --output=avail -BG /` is at least 30G (`disk grown`)
- [ ] **Step 2: Run it and watch it fail.** Expected: FAIL, because `ci/start-vm.sh` is missing.
- [ ] **Step 3: Implement** the four files and delete the container files. Retries only around downloads.
- [ ] **Step 4: Run it locally.** Run `scripts/test-ci-vm.sh` (it boots a VM, about 2–5 min). Expected: all PASS. Then `pgrep -f qemu-system` shows no leftover VM.
- [ ] **Step 5: Commit** with the message "ci: boot the official Arch cloud image in QEMU instead of a container".

### Task 5V: fresh-install.sh and workflow on the VM

**Files:**
- Modify:
  - `ci/fresh-install.sh`
  - `.github/workflows/fresh-install.yml`
- Rename the inventory group `[containers]` to `[ci_vms]`.

**Interfaces:**
- Consumes: Task 4V scripts, `ci/assert-idempotent.sh`, `install.sh` `CONFIG_PULL=0`.
- Produces: `ci/fresh-install.sh`. Env: `CI_LOG_DIR` (default `./ci-logs`). It:
  1. Runs `start-vm.sh`.
  2. Copies the tracked files through `vm-exec.sh` (tar over stdin) into `~/arch-config`, then runs `git init -q` there.
  3. Runs 1 and 2: `CONFIG_PULL=0 ./arch-config/install.sh`, teed to `run1.log` and `run2.log`.
  4. Runs `assert-idempotent.sh run2.log ci`.
  5. On failure: prints the VM's `journalctl -b` tail and `console.log` tail.
  6. Always runs `stop-vm.sh`.

- [ ] **Step 1: Update the workflow.**
  - `checks` job: drop `scripts/test-ci-guard.sh`.
  - `fresh-install` job:
    - KVM udev rule (`KERNEL=="kvm", GROUP="kvm", MODE="0666", OPTIONS+="static_node=kvm"`, then `udevadm control --reload-rules && udevadm trigger --name-match=kvm`)
    - `apt-get install -y qemu-system-x86 qemu-utils genisoimage`
    - `actions/cache` for `~/.cache/arch-config-ci/cache`, keyed by the image's `.SHA256` content
    - a "VM self-test" step running `scripts/test-ci-vm.sh`
    - `ci/fresh-install.sh`
    - upload `ci-logs/` and the console log, `if: always()`
- [ ] **Step 2: Lint.** `docker run --rm -v "$PWD:/repo:ro" -w /repo rhysd/actionlint:latest -no-color` (an unprivileged one-off, safe). Expected: clean. Also run `bash -n` on every `ci/*.sh`.
- [ ] **Step 3: Rewrite** `ci/fresh-install.sh` per the Interfaces block. Rename the inventory group, then re-run `scripts/test-ci-host.sh` with the snapshots (Freya and Thor unchanged).
- [ ] **Step 4: Commit** with the message "ci: run the fresh-install test in the VM".
