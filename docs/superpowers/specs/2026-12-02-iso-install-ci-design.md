# CI: full install from the Arch ISO, with LUKS and Secure Boot (option C)

Date: 2026-12-02. Status: draft, waiting for the user's approval (decisions on scope taken 2026-12-02).
Follows `2026-11-30-ci-fresh-install-design.md`, which deferred this as "approach C".

## Intent

The existing fresh-install job (`.github/workflows/fresh-install.yml`) starts
from the Arch cloud image: SeaBIOS, no EFI, no LUKS, no UKI. The `ci` host sets
`secureboot_enabled: false`. So these parts of the real install path have
never run in CI:

- `pre-install.sh` (pacstrap, chroot setup, mkinitcpio UKIs, efibootmgr)
- booting the UKI and unlocking LUKS with sd-encrypt in the initramfs
- `deploys/50_secureboot` (sbctl key enrollment and signing), which can brick
  a machine and is marked "UNTESTED BY CI" in its own code

Option C adds a second CI job that runs this path in a UEFI VM, from the Arch
ISO all the way to a reboot with Secure Boot enforcing.

## Goals

1. Boot the current Arch ISO in QEMU with OVMF Secure Boot firmware that
   starts in Setup Mode (no keys enrolled).
2. Do the disk setup that the `pre-install.sh` header lists as manual: GPT,
   EFI partition, LUKS2, LVM (root, home), mkfs, and mounts at /mnt, /mnt/efi
   and /mnt/home.
3. Run the repo's `pre-install.sh` with no prompts.
4. Reboot into the installed system: the firmware boots the "Arch Linux" UKI
   entry, the LUKS passphrase is typed over the serial console, and the system
   comes up.
5. Run `install.sh` once (pyinfra, the default) with Secure Boot enabled for
   this host.
6. Reboot and check that Secure Boot is enforcing, that the running boot came
   from the signed UKI, and that `sbctl verify` is clean.
7. Check re-signing after a kernel update: reinstall `linux`, check that
   `sbctl verify` is still clean, reboot again and check that Secure Boot is
   still on. An unsigned UKI after an update is the realistic way to brick a
   machine.

8. Every fix the job needs in the Secure Boot code lands in the same PR, and
   the job ends green.

## Non-goals

- A real disk-setup script for hardware. The user chose a CI-only helper
  (2026-12-02). The manual steps in the `pre-install.sh` header stay the
  documented hardware path.
- Idempotency (a second `install.sh` run). The existing job keeps that check.
- GPU drivers (Thor's nvidia), paperless-ai/Ollama, Hyprland at runtime, the
  real firmware setup screens, and the TPM.
- A negative test, i.e. checking that an unsigned image is refused.
  `secure_boot: true` from the firmware is enough. A builder can add this
  later if it's cheap.

## Anti-goals (a failure even if it works)

- `pre-install.sh` behaves differently on real hardware when the new
  environment variables are unset. Interactive use must stay the same.
- The new job slows down or flakes ordinary package PRs. It runs on its own
  triggers and never gates the existing job.
- Running it locally touches the host: no root, no privileged containers
  (never on the user's machine), and no access to the host's EFI variables.
  As with `ci/start-vm.sh`, everything stays under `$CI_VM_DIR`.

## Constraints

- GitHub-hosted `ubuntu-latest` with KVM, same as the existing job. Timeout
  of 150 minutes.
- Also runnable locally on the user's Arch machines. Firmware paths differ:
  Ubuntu's `ovmf` package ships `/usr/share/OVMF/OVMF_CODE_4M.secboot.fd`
  and `OVMF_VARS_4M.fd`; Arch's `edk2-ovmf` ships
  `/usr/share/edk2/x64/OVMF_CODE.secboot.4m.fd` and `OVMF_VARS.4m.fd`. The
  start script finds whichever exists. The VARS template must be the empty
  one (Setup Mode), never `*.ms.fd` (Microsoft keys preenrolled).
- Secure Boot OVMF needs `-machine q35,smm=on` and
  `-global driver=cfi.pflash01,property=secure,value=on`. CODE is read-only
  pflash; a per-run writable copy of VARS is the NVRAM, so boot entries and
  enrolled keys survive reboots.
- Throwaway secrets only: the LUKS passphrase and passwords are fixed strings
  in the CI scripts.

## Approaches considered

- **A. A separate CI job (chosen by the user).** Its own workflow file, so
  path filters work. It runs weekly, on manual dispatch, and on push/PR when
  the boot path changes. A broken boot never blocks package PRs.
- **B. Replace the cloud-image start in the existing job.** The most
  coverage per run, but every PR gets about 15 minutes slower, and serial
  console flakiness would fail unrelated changes.
- **C. A local-only script.** The cheapest, but it only runs when someone
  remembers, which is why `pre-install.sh` has gone untested so far.

## Design

### Workflow: `.github/workflows/iso-install.yml`

- Triggers: `workflow_dispatch`; weekly `schedule` on a different slot than
  fresh-install (for example Wednesday 03:17 UTC); `push` to main and
  `pull_request`, both with `paths:` set to `pre-install.sh`, `install.sh`,
  `pyinfra/deploys/50_secureboot/**`, `pyinfra/lib/ops.py`,
  `ansible/host_vars/ci-uefi.yml`, `ci/**` and the workflow file itself.
- Steps: checkout; enable KVM (as in fresh-install); apt install
  `qemu-system-x86 qemu-utils genisoimage ovmf`; free disk space; cache the
  ISO keyed on its sha256; run `ci/iso-install.sh`; upload `ci-logs/` always
  (serial console log, install log, check output).
- Pinned actions, `permissions: contents: read`, and a concurrency group, as
  in the existing workflow.

### Host: `ansible/host_vars/ci-uefi.yml`

A new host, separate from `ci` so the existing job keeps its switches. It is
the same as `ci.yml` except `hostname: ci-uefi` and
`secureboot_enabled: true`, with a comment explaining why. Add it to
`ansible/inventory` under `[ci_vms]` so the Ansible syntax check and the
pyinfra data loader both accept it. pyinfra picks host_vars by
`/etc/hostname`, which `pre-install.sh` sets from `NEW_HOSTNAME`.

### `pre-install.sh` changes

- `ROOT_PASSWORD` and `USER_PASSWORD`: when set, apply them with `chpasswd`
  inside the chroot instead of the interactive `passwd` calls. When unset,
  keep the current prompts.
- `KERNEL_CMDLINE_EXTRA` (default empty): appended to the
  `/etc/kernel/cmdline` line. CI passes `console=tty0 console=ttyS0,115200`,
  so the LUKS prompt also shows on the serial port. This is useful on
  hardware with a serial console too.
- **Fix the hostname bug (user decision 2026-12-02).** Bash always sets
  `$HOSTNAME`, so `HOSTNAME="${HOSTNAME:-Thor}"` never falls back. On the ISO
  the installed system is named `archiso` and `install.sh` then fails (no
  `host_vars/archiso.yml`). Rename the variable to `NEW_HOSTNAME`, with no
  default; `pre-install.sh` stops with a clear error when it is unset. Usage
  becomes `NEW_HOSTNAME=Thor ./pre-install.sh`. Update the header and any
  README text. Add a test in `scripts/` that runs the preflight with
  `NEW_HOSTNAME` unset and expects the error.
- Nothing else changes. CI runs this file from the synced checkout, so a PR's
  edits are what get tested.

### Secure Boot code fixes (in scope)

User decision 2026-12-02: bugs the new job finds in
`pyinfra/deploys/50_secureboot` or the secureboot ops in `pyinfra/lib/ops.py`
(`secureboot_enroll_and_sign`, `secureboot_verified`) are fixed in this same
work. Expected to fail first: `chattr -i`, `enroll-keys --microsoft`, and
re-signing after a kernel reinstall. Each fix gets a pytest where the logic is
pure. Done means the job passes; then the "UNTESTED BY CI" notes in both files
are replaced by a pointer to this job. The Ansible secureboot role is not
tested by this job; when the same bug exists there, fix it too and say so in
the commit, without claiming that it was tested.

### Scripts in `ci/` (CI-only)

- `ci/start-iso-vm.sh`: downloads and caches
  `iso/latest/archlinux-x86_64.iso` and checks it against `sha256sums.txt`
  (same retry and cache pattern as `start-vm.sh`). It creates an empty 50G
  qcow2 and a per-run VARS copy, and builds a cloud-init `cidata` seed (the
  Arch ISO runs cloud-init) that puts the throwaway SSH key on root. It boots
  QEMU with ISO and disk, OVMF Secure Boot firmware, user networking
  (SSH forward as today), and the serial port on a unix socket plus a log
  file. Then it waits for SSH as root.
- `ci/vm-exec.sh`: gains `VM_USER` (default `ci`) so the same helper reaches
  root on the live ISO.
- `ci/iso/disk-setup.sh` (runs in the live ISO): partitions `/dev/vda`
  (1 GiB ESP, the rest LUKS2), runs `cryptsetup luksFormat` and `open`
  `cryptlvm` with the fixed passphrase on stdin, creates VG `vg0` with LVs
  `root` (about 40G) and `home` (the rest; no swap, which also covers the
  no-swap branch), then mkfs (ext4, vfat) and the mounts the header
  describes. Its header says it is CI-only and mirrors the `pre-install.sh`
  header, and must be kept in step with it.
- `ci/iso-install.sh` (orchestrator, like `fresh-install.sh`):
  1. Run `start-iso-vm.sh`. Sync the checkout to `/root/arch-config` in the
     live ISO.
  2. Run `disk-setup.sh`, then `pre-install.sh` with `LUKS_PART=/dev/vda2`,
     `EFI_PART=/dev/vda1`, `NEW_HOSTNAME=ci-uefi`, `USERNAME=ci`, the
     passwords, and `KERNEL_CMDLINE_EXTRA`.
  3. CI-only access to the installed system, done by `arch-chroot` from the
     live ISO and recorded in the log as CI-only: install `openssh`, enable
     `sshd`, install the authorized key for `ci`, add a NOPASSWD sudoers
     drop-in for `ci` (as the cloud image does today), and enable
     `loginctl enable-linger ci`.
  4. Unmount, power off, and start QEMU again from the disk only (no ISO,
     same VARS). Watch the serial log for the passphrase prompt, write the
     passphrase and a newline to the serial socket, and wait for SSH as `ci`.
  5. First boot checks: `BootCurrent` matches the "Arch Linux" entry, root is
     on `/dev/mapper/vg0-root` above a crypt device, and the hostname is
     `ci-uefi`.
  6. Sync the checkout into `~/arch-config` (`sync-repo.sh`, overwriting the
     GitHub clone made by `pre-install.sh`), then run
     `CONFIG_PULL=0 ./arch-config/install.sh` once and tee the log.
  7. Reboot (passphrase again) and run `ci/check-secureboot.sh`.
  8. Reinstall `linux` (`pacman -S --noconfirm linux`), run
     `sbctl verify`, reboot (passphrase again), then run
     `check-secureboot.sh` again.
- `ci/check-secureboot.sh`, in the same PASS/FAIL style as `check-vm.sh`:
  `sbctl status --json` has `secure_boot: true` and `setup_mode: false`;
  `sbctl verify` lists no unsigned file under `/efi`; `BootCurrent` is the
  "Arch Linux" entry; the LUKS root is mounted.
- A shared helper for "reboot, type the passphrase, wait for the new
  boot_id", reused in steps 4, 7 and 8. Use the boot_id comparison from
  `start-vm.sh`.

## Risks for the builder to check first

1. **Does OVMF enforce Secure Boot once sbctl enrolls PK, with no trip
   through the setup UI?** Expected yes for the edk2 secboot build. If not,
   look for a way to set it from the OS (for example the `SecureBootEnable`
   variable) and record the result. If it can't be done, stop and bring it
   back to the user.
2. **The serial LUKS prompt with plymouth in the initramfs.** Plymouth uses
   serial consoles unless `plymouth.ignore-serial-consoles` is set, and
   systemd-ask-password goes to `/dev/console` (the last `console=`).
   Confirm the prompt text that appears and match on it. If it doesn't
   appear, fall back to QEMU monitor `sendkey` after a fixed wait.
3. **`sbctl enroll-keys --microsoft` in OVMF.** It should work. The
   `chattr -i` step in `secureboot_enroll_and_sign` also runs here for the
   first time.
4. **cloud-init on the ISO.** The current ISO reads a NoCloud `cidata`
   volume. If that changes, fall back to the ISO's documented SSH options.

A quick spike of risks 1 and 2 (boot the ISO, enroll with sbctl by hand,
reboot, look at `sbctl status`) before writing the full scripts is
recommended.

## Calls made while writing (check these)

- A new host `ci-uefi` instead of switching `ci` (keeps the existing job unchanged).
- CI-only SSH, NOPASSWD sudo and linger are added by `arch-chroot` after
  `pre-install.sh`. `install.sh`'s sudo-password path is not tested, as before.
- `install.sh` runs in full (about 20 minutes) and not only the Secure Boot
  feature. Deploys can touch the boot path, and this is the real path.
- `KERNEL_CMDLINE_EXTRA` is how the serial console gets added.
- No swap LV, so the no-swap branch is the one tested.
- A 50G disk; root about 40G.

## Left to the builder

Exact partition and LV sizes; how the serial watch is written (a socat
reader on the socket, or a loop over the log file); the timeouts; the log
file names; whether `disk-setup.sh` and `check-secureboot.sh` get unit tests
in `scripts/` like the other CI scripts (recommended where a function is
pure); and the README/CLAUDE.md wording for running it locally.
