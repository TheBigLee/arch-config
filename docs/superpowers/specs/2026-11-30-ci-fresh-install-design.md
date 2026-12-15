# CI fresh-install test — design

## Intent

The arch-config setup (install.sh + Ansible + chezmoi) has only ever been run
on the two real machines, Freya and Thor, which carry years of state. Bugs that
only show on a clean machine slip through. Example: `/etc/sddm.conf.d` exists on
Freya only because of an old manual file, so the desktop role would have failed
on any fresh install, and the play would have stopped before chezmoi ran.

Goal: every change to the repo, and once a week regardless, runs the real
bootstrap on a clean Arch system. A second run must change nothing. This also
becomes the test bed for the planned pyinfra spike (a separate design, later).

## Goals

- A GitHub Actions workflow that runs a fresh install of the current commit in
  a clean VM booted from the official Arch cloud image.
- It runs the real `install.sh` path, not a hand-written copy of the steps.
- Pass criteria:
  1. The first run succeeds.
  2. The second run succeeds and its play recap shows `changed=0` and `failed=0`.
- Triggers: push to `main`, pull requests (user change 2026-11-30: a branch with a PR ran twice), a weekly schedule, and manual
  dispatch. The weekly run catches upstream drift: AUR packages that vanish or
  change, and Arch changes.
- Fast feedback: a separate quick job runs `ansible-playbook --syntax-check`, so
  plain YAML errors don't wait 20+ minutes.

## Non-goals

- `pre-install.sh` (partitioning, UKI, bootloader) and real booting: these need a
  VM (approach C), deferred until `pre-install.sh` changes or breaks.
- Secure Boot, the GPU drivers on Thor, and paperless-ai/Ollama.
- The Hyprland session at runtime (visual or behavioural checks). The local
  `scripts/test-hypr-*` tools need a live session and stay local.
- Triggering on dot-chezmoi pushes. CI clones dot-chezmoi `main`; a broken
  dotfile there is caught by the weekly run or the next arch-config push (user
  decision, 2026-11-30).
- Testing Freya- or Thor-specific host_vars. CI uses its own `ci` host, built
  from the shared `vars/packages.yml`.

## Anti-goals (a failure even if CI is green)

- CI-only special cases scattered through the roles. Every difference for CI
  must be a named host_vars switch in `host_vars/ci.yml`, defaulting to the
  real behaviour, with a one-line reason next to it.
- A flaky job: random red runs train you to ignore it. Retries are only allowed
  around network downloads, never around the assertions.
- The real machines' behaviour changes because of CI work. Freya and Thor runs
  must be unaffected; their play recaps stay as before.

## Constraints

- The repo is public on GitHub, so Actions minutes are free. Standard
  `ubuntu-latest` runners: about 14 GB free disk, 6 h job limit.
- Packages: 177 pacman and 22 AUR (mostly `-bin`) from `vars/packages.yml`, plus
  `pkgbuild_packages` (kharon). The full package set has to install, because that
  is what a fresh machine gets.
- `install.sh` today asks for the sudo password (`--ask-become-pass`), always
  clones or pulls the config repo from GitHub, and installs paru from the AUR.
- The playbook pre_task does a full `pacman -Syu` on every run (user decision,
  2026-11-29).
- chezmoi is gated by hostname: a host named `ci` gets no desktop dotfiles and no
  1.7 GB Wallpaper-Bank clone. It does get the shared dotfiles (zsh, nvim, …).

## Approaches considered

- A. A privileged Arch container with systemd as init, on GitHub Actions. First
  choice, then dropped (2026-11-30). Run locally, it killed the user's graphical
  session. On the runner, every finding was Docker making the system unlike a
  real machine (noexec `/tmp`, trimmed `pacman.conf` and missing files,
  bind-mounted `/etc/hosts` and `/etc/hostname`). Each needed a workaround, and
  more would have followed.
- B. A plain container without systemd. Rejected: no service could start.
- **V. A QEMU/KVM VM booted from the official Arch cloud image (chosen,
  2026-11-30).** A real, pacstrapped Arch system: real systemd, `/tmp`, stock
  `pacman.conf`, plain `/etc` files. Unprivileged, so it is also safe to run
  locally. It does not test `pre-install.sh`, LUKS or the UKI boot.
- C. A full VM install from the Arch ISO that also runs `pre-install.sh` (LUKS,
  LVM, UKI, real boot, Secure Boot in OVMF). Deferred to its own design, built
  on top of V later (user decision, 2026-11-30).

The user chose V, with the weekly schedule (catch upstream drift as well as
their own changes).

## Design

### Workflow `.github/workflows/fresh-install.yml`

- Job `checks`: playbook `--syntax-check` and the local script tests.
- Job `fresh-install` (timeout about 120 min):
  1. Enable KVM for the runner user (udev rule for `/dev/kvm`), install QEMU and
     `genisoimage`.
  2. Download the latest `Arch-Linux-x86_64-cloudimg.qcow2` from
     `https://geo.mirror.pkgbuild.com/images/latest/` and check it against its
     `.SHA256` file.
  3. Boot it with a copy-on-write overlay disk resized to fit the full package
     set (about 40 GB), user-mode networking with SSH forwarded to the host, and
     a cloud-init NoCloud seed (`cidata` ISO) that sets:
     - hostname `ci`
     - user `ci` in `wheel` with passwordless sudo and a throwaway SSH key
     - pacman pinned to one Arch Linux Archive day (yesterday, UTC), so both runs
       see the same packages
     - lingering for `ci`, so user units and the session bus exist
  4. Wait for SSH and for cloud-init to finish.
  5. Copy the checked-out commit into `/home/ci/arch-config` (with `git init`,
     so `install.sh` treats it as present and `CONFIG_PULL=0` keeps it).
  6. Run 1: `install.sh` as `ci` over SSH. It must succeed.
  7. Run 2: the same. It must succeed, and its play recap for host `ci` must
     show `changed=0 failed=0`.
  8. On failure, print the VM's `journalctl -b` tail. Logs are uploaded as an
     artifact.
- Triggers: push to `main`, pull requests, weekly schedule, manual dispatch.
  Push is limited to `main` so a branch with an open PR does not run twice
  (user change, 2026-11-30).
- The same scripts run locally (unprivileged QEMU), for example to debug a
  failure.

### `install.sh` changes (small, also useful outside CI)

- When `sudo -n true` succeeds (passwordless sudo), drop `--ask-become-pass`.
  Otherwise ask as today.
- An env switch, `CONFIG_PULL=0`, skips the `git pull` when the config repo is
  already present. CI uses it to test the copied commit instead of GitHub
  `main`. The default stays as today.
- No other behaviour changes. Freya and Thor bootstraps are unaffected.

### Inventory and `host_vars/ci.yml`

- `inventory`: a new group `[containers]` with `ci ansible_connection=local`.
- `host_vars/ci.yml`: `hostname: ci`, `timezone: UTC`, empty
  `extra_pacman_packages`, `extra_aur_packages` and `extra_services_enable`,
  plus the CI switches.
- CI switches. Each is a new variable whose default keeps today's behaviour,
  set only in `ci.yml` with a reason:
  - `secureboot_enabled: false`. The cloud image boots without Secure Boot. The
    playbook gates the `secureboot` role on it, like `paperless_ai_enabled`.
  - Only further switches the builder proves necessary, each with its reason.
    In a real VM none are expected.

### Pass/fail check

- A small script (for example `ci/assert-idempotent.sh`) reads the second run's
  output and fails unless the `ci` recap line has `changed=0` and `failed=0`.
  If a task reports changed on the second run, the output names it, so it is
  quick to fix.

### Fit for the pyinfra spike

- Steps 1–5 (VM and machine prep) are independent of the config tool.
  Steps 6–7 call `install.sh`, which is the only place that knows about Ansible.
  A pyinfra spike can swap what `install.sh` (or a variant) runs and keep the
  same VM, prep and idempotence check (pyinfra has its own "no changes"
  summary).

## Expected first-run findings (not bugs in this design)

The first CI runs will probably surface real fresh-install bugs, like the
`/etc/sddm.conf.d` one. Fixing real bugs goes in the roles. Anything that only
fails because it is a VM goes in `ci.yml` as a named switch.

## Left to the builder

- QEMU flags (CPU count, memory, disk size), the cloud-init user-data details,
  and how commands run as `ci` over SSH in its user session.
- Whether disk needs freeing on the runner, and how.
- Whether the playbook enabling NetworkManager next to the image's
  systemd-networkd keeps SSH reachable; handle it in the VM setup if not.
- The weekly cron time.
- Retry wrappers around network steps, if downloads prove flaky. Never around
  the assertions.
- The exact recap parsing.
