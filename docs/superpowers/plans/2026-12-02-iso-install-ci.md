# ISO install CI (option C) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A second CI job installs Arch from the ISO in a UEFI VM (CI disk helper, then `pre-install.sh`, LUKS unlock over serial, `install.sh`), and checks that Secure Boot is enforcing, including after a kernel reinstall.

**Architecture:** New `ci/` scripts next to the existing cloud-image ones, reusing `vm-exec.sh` and `sync-repo.sh`. QEMU q35 with OVMF Secure Boot firmware and a per-run VARS file. The serial port is a unix socket so the passphrase can be typed. A separate workflow file, so path filters work. Product changes: `pre-install.sh` (NEW_HOSTNAME, non-interactive passwords, extra cmdline) and whatever the Secure Boot code needs to go green.

**Tech Stack:** bash, QEMU/KVM, OVMF (edk2), cloud-init NoCloud, socat, sbctl, pyinfra (Python, pytest, ruff), GitHub Actions.

**Spec:** `docs/superpowers/specs/2026-12-02-iso-install-ci-design.md` (in the main checkout `/home/bigli/arch-config`, uncommitted like all docs/). Read it first.

## Global Constraints

- Never run privileged containers or touch host EFI vars; unprivileged QEMU only, all state under `$CI_VM_DIR` (default `~/.cache/arch-config-ci`). Running locally on the user's machine is fine.
- `pre-install.sh` with the new env vars unset behaves as today, except that `NEW_HOSTNAME` is now required.
- VARS template is the empty one (Setup Mode): Ubuntu `/usr/share/OVMF/OVMF_VARS_4M.fd` + `OVMF_CODE_4M.secboot.fd`; Arch `/usr/share/edk2/x64/OVMF_VARS.4m.fd` + `OVMF_CODE.secboot.4m.fd`. Never `*.ms.fd`.
- QEMU flags for SB: `-machine q35,smm=on -global driver=cfi.pflash01,property=secure,value=on`, CODE as `if=pflash,format=raw,unit=0,readonly=on`, VARS copy as `unit=1`.
- Throwaway constants: LUKS passphrase `ci-luks-passphrase`, root/user password `ci`.
- Host `ci-uefi`, user `ci`, mapper `cryptlvm`, VG `vg0`, LVs `root`/`home`, ESP `/dev/vda1`, LUKS `/dev/vda2`.
- The existing fresh-install workflow and the `ci` host stay unchanged.
- Separate SSH port for this VM: `VM_SSH_PORT` default `2223` in the new scripts, so both jobs can run locally side by side.
- Bash scripts follow the existing `ci/` style: `set -euo pipefail`, a header comment with env vars, `retry` on network steps only.
- Commit messages end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Work on a branch `iso-install-ci` from `origin/main`.

## Review Focus

1. `NEW_HOSTNAME` unset or empty on real hardware: clear error before anything is checked or written (test in Task 1).
2. Password env vars unset: the interactive `passwd` prompts stay (test in Task 1).
3. The passphrase prompt never shows on serial: fail within 5 min with the serial log tail, never hang to the 150-min timeout (Task 4, `unlock-boot.sh`).
4. Booted from the fallback UKI, from the ISO, or with Secure Boot off: `check-secureboot.sh` must fail, not pass (unit test of its parsing in Task 5).
5. Firmware files missing locally: `start-iso-vm.sh` names the package to install (`edk2-ovmf` / `ovmf`) (Task 3).

---

### Task 1: `pre-install.sh`: NEW_HOSTNAME, non-interactive passwords, extra cmdline

**Files:**
- Modify: `pre-install.sh` (config block lines ~55-62, preflight ~73, cmdline heredoc ~185, passwd calls ~268-272, header and final messages)
- Modify: `README.md:51-57` (usage: `NEW_HOSTNAME=Thor bash pre-install.sh`; drop HOSTNAME from "edit the variables")
- Create: `scripts/test-pre-install.sh`
- Modify: `.github/workflows/fresh-install.yml` "Script tests" step: add `scripts/test-pre-install.sh`

**Interfaces:**
- Produces: env vars `NEW_HOSTNAME` (required), `ROOT_PASSWORD`, `USER_PASSWORD`, `KERNEL_CMDLINE_EXTRA` (optional) on `pre-install.sh`. Task 4 passes all four.

- [ ] **Step 1: Write the failing tests** in `scripts/test-pre-install.sh` (style of `test-install-sh.sh`: `pass`/`failed`, exit `$fail`, runs as non-root):
  - `env -u NEW_HOSTNAME bash pre-install.sh` exits non-zero and stderr contains `NEW_HOSTNAME`, and does not contain `Run this script as root` (the hostname check comes first, before the root check).
  - `NEW_HOSTNAME= bash pre-install.sh` behaves the same.
  - `grep -q 'HOSTNAME:-' pre-install.sh` finds nothing (the old fallback is gone).
  - The chroot heredoc writes `/etc/kernel/cmdline` with `${KERNEL_CMDLINE_EXTRA:+ $KERNEL_CMDLINE_EXTRA}` (or an equivalent passed argument): assert with grep that `KERNEL_CMDLINE_EXTRA` reaches the `cmdline` line.
  - The `passwd` prompts remain on the path where the variables are unset: assert that `arch-chroot /mnt passwd` is still present and guarded by `[[ -z "${ROOT_PASSWORD:-}" ]]`-style checks (grep).
- [ ] **Step 2: Run** `scripts/test-pre-install.sh`. Expected: FAIL on the hostname cases.
- [ ] **Step 3: Implement.** Replace `HOSTNAME` with `NEW_HOSTNAME` everywhere (it is passed into the chroot as `$1`; the chroot-side name can stay local). Add `[[ -n "${NEW_HOSTNAME:-}" ]] || error "Set NEW_HOSTNAME (bash's own \$HOSTNAME is the live ISO's name): NEW_HOSTNAME=Thor bash pre-install.sh"` as the first preflight line. Pass `KERNEL_CMDLINE_EXTRA` into the chroot as an extra argument and append it to the cmdline line. When `ROOT_PASSWORD` or `USER_PASSWORD` is set, run `printf '%s:%s\n' user pass | arch-chroot /mnt chpasswd` for it; otherwise keep the `passwd` prompt. Update the header comment and README.
- [ ] **Step 4: Run** `scripts/test-pre-install.sh` and `bash -n pre-install.sh`. Expected: all PASS.
- [ ] **Step 5: Commit** `pre-install: require NEW_HOSTNAME, allow non-interactive passwords` (explain the bash `$HOSTNAME` bug in the body).

### Task 2: Spike: does OVMF enforce Secure Boot after sbctl enrolls? (throwaway)

No files are kept. The question is whether enrollment from the OS enforces Secure Boot with no trip through the firmware UI (spec risk 1).

- [ ] **Step 1:** Locally, boot the Arch ISO with OVMF secboot CODE and a fresh empty VARS copy (flags from Global Constraints), `-nographic` and serial on stdio. Add `console=ttyS0` at the ISO boot menu if needed.
- [ ] **Step 2:** In the live env, run `pacman -Sy --noconfirm sbctl && sbctl status && sbctl create-keys && sbctl enroll-keys --microsoft`. Expected: `Setup Mode: Enabled` before enrolling; enrollment succeeds. Note whether `chattr -i` on `KEK-*`/`db-*` was needed.
- [ ] **Step 3:** Reboot with the same VARS. Expected: the firmware refuses the unsigned ISO bootloader ("Access Denied" / "Security Violation"). That proves enforcement.
- [ ] **Step 4: Decide.** If it is enforced, continue. If not, try setting it from the OS (the `SecureBootEnable` variable). If that fails as well, **stop and report to the user**. Write the result (enforced yes/no, chattr needed yes/no, exact prompt strings) into the PR description notes.

### Task 3: VM plumbing: host `ci-uefi`, `VM_USER`, `start-iso-vm.sh`

**Files:**
- Create: `ansible/host_vars/ci-uefi.yml` (copy of `ci.yml`; `hostname: ci-uefi`, `secureboot_enabled: true # UEFI VM with OVMF in Setup Mode (ci/iso-install.sh)`; header names the job)
- Modify: `ansible/inventory` (add `ci-uefi ansible_connection=local` under `[ci_vms]`)
- Modify: `scripts/test-ci-host.sh` (loop gets `ci-uefi:true`)
- Modify: `ci/vm-exec.sh` (`VM_USER`, default `ci`; documented in header)
- Create: `ci/iso/user-data.tmpl` (cloud-config for the live ISO: `@SSH_PUBKEY@` in root's `ssh_authorized_keys`, nothing else)
- Create: `ci/start-iso-vm.sh`
- Create: `ci/iso/serial-send.sh`

**Interfaces:**
- Produces:
  - `ci/start-iso-vm.sh [--from-disk]`. Without the flag it creates a new disk (`$dir/iso-disk.qcow2`, 50G), a fresh VARS copy (`$dir/OVMF_VARS.fd`), the ISO seed and the key, boots from the ISO, and waits for SSH as root. With `--from-disk` it reuses the disk and VARS, attaches no ISO and no seed, and **does not wait** (the caller unlocks LUKS).
  - Files under `$dir`: `iso-console.log` (serial log), `iso-serial.sock` (serial socket), `iso-qemu.pid`, `id_ed25519` (the same key name `vm-exec.sh` reads).
  - `ci/iso/serial-send.sh <text>` writes text plus a newline to `iso-serial.sock` (socat).
  - `ci/stop-vm.sh`: reuse with `CI_VM_PIDFILE` env (default `qemu.pid`), or add `ci/stop-iso-vm.sh`. Builder's choice, but keep only one kill implementation.
  - Env: `CI_VM_DIR`, `VM_SSH_PORT` (default 2223), `VM_MEM` (8G), `VM_CPUS`, `ISO_URL_BASE` (`https://geo.mirror.pkgbuild.com/iso/latest`).

- [ ] **Step 1: Failing test:** add `ci-uefi:true` to `scripts/test-ci-host.sh` and run it. Expected: FAIL (no host).
- [ ] **Step 2:** Add the host_vars file and the inventory line. Run `scripts/test-ci-host.sh`, then `cd pyinfra && uv run pytest -q`. Expected: PASS.
- [ ] **Step 3:** Implement `VM_USER` in `vm-exec.sh`, then `start-iso-vm.sh`. ISO caching mirrors `start-vm.sh`: fetch `sha256sums.txt`, check the `archlinux-x86_64.iso` line, and download only on mismatch. QEMU runs with `-chardev socket,id=s0,path=$dir/iso-serial.sock,server=on,wait=off,logfile=$dir/iso-console.log -serial chardev:s0`, `-display none`, `-daemonize`, hostfwd to `$VM_SSH_PORT`, the disk as `if=virtio`, and the ISO as `-cdrom` with `-boot d` only without `--from-disk`. If neither firmware path exists, `fail "install edk2-ovmf (Arch) or ovmf (Ubuntu)"`.
- [ ] **Step 4: Verify locally:** `VM_USER=root ci/start-iso-vm.sh && VM_USER=root VM_SSH_PORT=2223 ci/vm-exec.sh 'test -d /sys/firmware/efi && cat /sys/firmware/efi/efivars/SetupMode-* | od -An -tu1'`. Expected: the last byte is `1` (Setup Mode). Then stop the VM.
- [ ] **Step 5: Commit** `ci: UEFI VM from the Arch ISO, host ci-uefi`.

### Task 4: Disk setup, pre-install, first encrypted boot

**Files:**
- Create: `ci/iso/disk-setup.sh` (runs in the live ISO as root)
- Create: `ci/iso/ci-access.sh` (runs in the live ISO after pre-install; CI-only access to the installed system)
- Create: `ci/iso/unlock-boot.sh`
- Create: `ci/iso-install.sh` (orchestrator; this task covers steps 1–5 of the spec, Task 5 adds the rest)

**Interfaces:**
- Consumes: Task 1 env vars; Task 3 `start-iso-vm.sh`, `serial-send.sh`, `VM_USER`.
- Produces:
  - `disk-setup.sh <disk> <passphrase-file>` creates the layout from Global Constraints: 1 GiB ESP and LUKS2 on the rest; `root` 40G and `home` the rest; ext4 and vfat; mounts at `/mnt`, `/mnt/efi` and `/mnt/home`. It refuses to run unless `/run/archiso` exists, so it can never run on a real system.
  - `ci-access.sh <pubkey>` uses `arch-chroot /mnt` to install `openssh`, enable `sshd`, install the authorized key for `ci`, write `/etc/sudoers.d/90-ci` with `ci ALL=(ALL) NOPASSWD: ALL` (checked with `visudo -cf`), and create `/var/lib/systemd/linger/ci`. It prints `CI-ONLY:` before each change.
  - `unlock-boot.sh [--reboot]`: with `--reboot`, record `boot_id` over SSH and run `sudo systemctl reboot`. Then wait (≤5 min) for the serial log to show the passphrase prompt. Count prompts by comparing the line count from before the wait, so an old prompt is not matched. Send the passphrase, then wait (≤5 min) for SSH as `ci` with a new `boot_id`. On timeout, fail with `tail -60 iso-console.log`.
  - `ci/iso-install.sh` functions `vm()` and `root()` (`VM_USER=root`), and a `CI_LOG_DIR` like `fresh-install.sh`. On exit it stops the VM and copies `iso-console.log` into the logs.

- [ ] **Step 1:** Write `disk-setup.sh` and `ci-access.sh`. Check with `bash -n` and `shellcheck` (if installed).
- [ ] **Step 2:** Write `iso-install.sh` steps 1–3:
  - Start the VM from the ISO.
  - `sync-repo.sh` into `/root/arch-config`, with `VM_USER=root` (works if `sync-repo.sh` goes through `vm-exec.sh`).
  - Run `disk-setup.sh /dev/vda`.
  - Run `pre-install.sh` with `LUKS_PART=/dev/vda2 EFI_PART=/dev/vda1 NEW_HOSTNAME=ci-uefi USERNAME=ci ROOT_PASSWORD=ci USER_PASSWORD=ci KERNEL_CMDLINE_EXTRA='console=tty0 console=ttyS0,115200'`.
  - Run `ci-access.sh`.
  - Run `umount -R /mnt` and `poweroff`, and wait for QEMU to exit.
- [ ] **Step 3: Verify locally** up to that point. Expected: `pre-install.sh` prints `=== Pre-install complete ===`, and `efibootmgr` in the live ISO lists "Arch Linux" and "Arch Linux (fallback)".
- [ ] **Step 4:** Add the steps that start from the disk (`start-iso-vm.sh --from-disk`), unlock (`unlock-boot.sh`, no `--reboot`) and run the first boot checks:
  - `efibootmgr | grep BootCurrent`. Its number matches the "Arch Linux" entry (not the fallback).
  - `findmnt -no SOURCE /` is `/dev/mapper/vg0-root`.
  - `lsblk -no TYPE` contains `crypt`.
  - `hostname` is `ci-uefi`.

  Capture the actual prompt string from the serial log (spec risk 2). If no prompt appears on serial, switch `unlock-boot.sh` to QEMU monitor `sendkey` after a fixed wait, and note why in its header.
- [ ] **Step 5: Verify locally:** `ci/iso-install.sh` (in its current form) ends with all first-boot checks PASS.
- [ ] **Step 6: Commit** `ci: install from the ISO and boot the encrypted UKI`.

### Task 5: install.sh, Secure Boot checks, kernel reinstall, and Secure Boot fixes

**Files:**
- Create: `ci/check-secureboot.sh`
- Create: `scripts/test-check-secureboot.sh` (feeds canned `sbctl status --json` / `sbctl verify` / `efibootmgr` text through the parsing functions)
- Modify: `ci/iso-install.sh` (spec steps 6–8)
- Modify as needed: `pyinfra/lib/ops.py` (`secureboot_enroll_and_sign`, `secureboot_verified`), `pyinfra/deploys/50_secureboot/deploy.py`, `pyinfra/tests/test_ops.py`; mirror the same bug fixes in `ansible/roles/secureboot/` if the bug exists there (the commit says the Ansible side is untested)

**Interfaces:**
- Consumes: Task 4 `unlock-boot.sh --reboot`, `vm()`.
- Produces: `ci/check-secureboot.sh`. It runs `vm` commands and prints PASS/FAIL lines like `check-vm.sh`, exiting 1 on any FAIL. The parsing lives in sourceable functions, guarded by `[[ "${BASH_SOURCE[0]}" == "$0" ]]` as in `install.sh`:
  - `sb_status_ok <json>`: `secure_boot` true and `setup_mode` false (use `jq`, which is in the VM; install it in `ci-access.sh` if it is missing).
  - `verify_clean <text>`: no line contains `is not signed`.
  - `boot_current_is_primary <efibootmgr-output>`: the BootCurrent entry's label is exactly `Arch Linux`.

- [ ] **Step 1: Write the failing tests** in `scripts/test-check-secureboot.sh`:
  - `sb_status_ok '{"secure_boot":true,"setup_mode":false}'` → 0; `{"secure_boot":false,"setup_mode":false}` → 1; `{"secure_boot":true,"setup_mode":true}` → 1.
  - `verify_clean` with all-✓ output → 0; with one `✗ /efi/EFI/Linux/arch-linux.efi is not signed` → 1.
  - `boot_current_is_primary`: `BootCurrent: 0001` with `Boot0001* Arch Linux` → 0; with `Boot0001* Arch Linux (fallback)` → 1; with `Boot0001* UEFI QEMU DVD-ROM` → 1.
- [ ] **Step 2: Run** the tests. Expected: FAIL (no script).
- [ ] **Step 3: Implement** `check-secureboot.sh`. Add `scripts/test-check-secureboot.sh` to the "Script tests" step of `fresh-install.yml`. Run the tests. Expected: PASS.
- [ ] **Step 4:** Extend `iso-install.sh`:
  - `sync-repo.sh` into `~ci/arch-config`.
  - `vm 'CONFIG_PULL=0 ./arch-config/install.sh' | tee $logs/install.log`.
  - `unlock-boot.sh --reboot`, then `check-secureboot.sh`.
  - `vm 'sudo pacman -S --noconfirm linux && sudo sbctl verify'`. Fail if any file `is not signed`.
  - `unlock-boot.sh --reboot`, then `check-secureboot.sh`.
- [ ] **Step 5: Run** `ci/iso-install.sh` locally. For each failure in the Secure Boot code:
  1. Write a pytest that reproduces it from canned command output.
  2. Fix it in `ops.py` or `deploy.py`.
  3. Run `cd pyinfra && uv run ruff check . && uv run ruff format --check . && uv run pytest -q`.
  4. Commit it separately as `secureboot: <fix>`.

  Re-run until the whole script passes. For failures that aren't in the Secure Boot code (CI plumbing), fix them in `ci/` instead.
- [ ] **Step 6:** Replace the `UNTESTED BY CI` notes in `deploys/50_secureboot/deploy.py` and in `ops.py` (`secureboot_enroll_and_sign`) with `Tested by ci/iso-install.sh (UEFI VM, OVMF Setup Mode).`, and change the `ci.yml` comment's wording if it still points there. Run pytest/ruff again.
- [ ] **Step 7: Verify:** `ci/iso-install.sh` passes end to end locally. Record the wall time.
- [ ] **Step 8: Commit** `ci: Secure Boot checks and kernel re-sign test`.

### Task 6: Workflow, PR, green run

**Files:**
- Create: `.github/workflows/iso-install.yml`
- Modify: `README.md` / `CLAUDE.md` (CI section, if one exists): one paragraph on the job and how to run it locally (`ci/iso-install.sh`, needs `edk2-ovmf`, `socat`, `qemu-base`)

**Interfaces:**
- Consumes: `ci/iso-install.sh` (Task 5).

- [ ] **Step 1:** Write the workflow. Copy the checkout, KVM, free-space and upload steps from `fresh-install.yml` with the same pinned action SHAs. Set:
  - apt packages `qemu-system-x86 qemu-utils genisoimage ovmf socat`
  - the ISO cache key from the `archlinux-x86_64.iso` line of `sha256sums.txt`, with `path: .vm/cache`
  - env `CI_VM_DIR: ${{ github.workspace }}/.vm` and `VM_MEM: 8G`
  - `timeout-minutes: 150`, concurrency group `iso-install-${{ github.ref }}`, `permissions: contents: read`
  - schedule `"17 3 * * 3"`
  - `paths:` on push (main) and pull_request: `pre-install.sh`, `install.sh`, `pyinfra/deploys/50_secureboot/**`, `pyinfra/lib/ops.py`, `ansible/host_vars/ci-uefi.yml`, `ci/**`, `.github/workflows/iso-install.yml`
  - the artifact name `iso-install-logs`
- [ ] **Step 2:** Run `actionlint` if available. Otherwise check the YAML with `python3 -c 'import yaml,sys;yaml.safe_load(open(sys.argv[1]))' .github/workflows/iso-install.yml`.
- [ ] **Step 3:** Push the branch and open the PR with `pull_request_create`.
  - The body covers what the job tests, the spike results from Task 2, each Secure Boot fix and the `NEW_HOSTNAME` change. It says plainly that the hardware path for the Ansible secureboot role is untested.
  - Link the PR.
- [ ] **Step 4: Verify:** both the `iso-install` and the `fresh-install` runs on the PR are green. Fix and push until they are. Report the run IDs and durations.
