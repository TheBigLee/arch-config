# Arch-config

Reproducible Arch Linux setup for two machines:

| Machine | Hardware |
|---------|----------|
| **Thor** | Desktop, Nvidia RTX 4080 |
| **Freya** | Lenovo ThinkPad X1 |

## Overview

Each layer has a clear scope:

```
pre-install.sh      Run once from Arch ISO — pacstrap + chroot config
install.sh          Run once after first boot — wires everything together
pyinfra/            Idempotent system config — re-run any time (default)
ansible/            Host data (YAML) for both tools; Ansible playbook as fallback
chezmoi             Dotfiles — re-apply any time with chezmoi apply
```

## Full setup flow

### 1. From the Arch ISO

Partition your disks, then set up LUKS + LVM manually:

```bash
# Open LUKS
cryptsetup open /dev/<luks-part> cryptlvm   # must match LUKS_MAPPER in pre-install.sh

# LVM inside LUKS
pvcreate /dev/mapper/cryptlvm
vgcreate vg0 /dev/mapper/cryptlvm
lvcreate -L 60G vg0 -n root
lvcreate -L 16G vg0 -n swap   # optional — pre-install.sh skips swap if absent
lvcreate -l 100%FREE vg0 -n home

# Format
mkfs.ext4 /dev/vg0/root      # or btrfs, xfs, etc.
mkfs.ext4 /dev/vg0/home
mkfs.fat -F32 /dev/<efi-part>

# Mount — note /efi not /boot
mount /dev/vg0/root /mnt
mkdir -p /mnt/{efi,home,boot}
mount /dev/vg0/home /mnt/home
mount /dev/<efi-part> /mnt/efi
```

Then run the pre-install script:

```bash
curl -O https://raw.githubusercontent.com/TheBigLee/arch-config/main/pre-install.sh
# Edit the variables at the top (LUKS_PART, EFI_PART, LVM_VG, USERNAME, ...)
vim pre-install.sh
# The hostname is required and must match a file in ansible/host_vars/
NEW_HOSTNAME=Thor bash pre-install.sh
```

`NEW_HOSTNAME` is an environment variable, not an editable default: bash sets
`$HOSTNAME` itself (to `archiso` on the ISO), so the script never reads that.

What it does:
- `pacstrap` — base, linux, lvm2, efibootmgr, networkmanager, zsh, plymouth, ...
- Swap — `mkswap`/`swapon` on `/dev/<LVM_VG>/<LVM_SWAP_LV>` if it exists
- `mkinitcpio` — `systemd` + `sd-encrypt` + `lvm2` hooks, UKI output to `/efi/EFI/Linux/`
- `/etc/kernel/cmdline` — `rd.luks.name=<uuid>=<LUKS_MAPPER> root=/dev/mapper/<LVM_VG>-<LVM_ROOT_LV>`
- `efibootmgr` — UEFI boot entries pointing directly to the UKIs (no bootloader)
- Creates user (wheel, sudo with password), enables NetworkManager, clones this repo

```bash
umount -R /mnt && reboot
```

---

### 2. After first boot

```bash
cd ~/arch-config
bash install.sh
```

What it does, in order:

| Step | What happens |
|------|-------------|
| Install base deps | `pacman -S git base-devel ansible` |
| Install paru | Builds from AUR if not present |
| Install chezmoi | Via paru |
| Clone config repo | Pulls this repo if not already present |
| Run pyinfra | `uv run pyinfra -y inventory.py run.py` in `pyinfra/` — includes `chezmoi init --apply`. `PROVISIONER=ansible` runs the Ansible playbook instead |

The Hyprland desktop needs no installer: packages come from `ansible/vars/packages.yml`,
system settings (SDDM theme, GTK/cursor theme, `input` group) from the `60_desktop` feature,
and all desktop dotfiles (Hyprland, waybar, rofi, kitty, …) from chezmoi.

---

### 3. Enable Secure Boot

After `install.sh` completes, the `50_secureboot` feature will have:
- Generated custom Secure Boot keys with `sbctl`
- Enrolled them (including Microsoft CA for hardware firmware compatibility)
- Signed all UKIs in `/efi/EFI/Linux/`

Reboot into UEFI firmware setup and **enable Secure Boot**. (Some firmware,
like the OVMF used by the ISO install test, enforces it as soon as the keys
are enrolled.)

To verify afterwards:

```bash
sbctl status      # should show: Secure Boot enabled, Setup Mode off
sbctl verify      # all files should show ✓
```

From this point on, sbctl's mkinitcpio post hook re-signs the UKIs automatically whenever they are rebuilt (e.g. kernel update).

---

## Adding a new machine

**1.** pyinfra needs no inventory entry: it picks `host_vars/<hostname>.yml` from
`/etc/hostname`. For the Ansible fallback only, add it to `ansible/inventory`:

```ini
[desktops]
Thor     ansible_connection=local
NewHost  ansible_connection=local
```

**2.** Create `ansible/host_vars/NewHost.yml`:

```yaml
hostname: NewHost
timezone: Europe/Zurich

extra_pacman_packages:
  - amd-ucode            # or intel-ucode — CPU microcode
  # GPU drivers, e.g. nvidia-open/nvidia-utils or mesa/vulkan-intel
extra_aur_packages: []
extra_services_enable: []
```

Desktop dotfiles in the chezmoi repo are host-gated (`.chezmoiignore` and the
monitor block in `~/.config/hypr/hyprland.lua`): add the new hostname there too.

**3.** Run `pre-install.sh` on the new machine with `NEW_HOSTNAME=NewHost`, then `install.sh`.

---

## Day-to-day usage

### Packages

Declared in `ansible/vars/packages.yml` (all machines) and
`ansible/host_vars/<hostname>.yml` (per machine). To find drift between what's
installed and what's declared:

```bash
./lint-packages.py
```

### Dotfiles

```bash
chezmoi diff          # see what's changed since last apply
chezmoi add ~/.config/foo/bar.conf    # track a new config file
chezmoi apply         # apply repo → machine
chezmoi cd            # jump to the chezmoi source directory
```

Dotfiles live in the separate [dot-chezmoi](https://github.com/TheBigLee/dot-chezmoi) repo
(`chezmoi_repo` in `ansible/vars/packages.yml`). Machine-specific templating belongs there.

### Re-running pyinfra

The deploy is idempotent — safe to re-run any time to drift back to desired state:

```bash
cd ~/arch-config/pyinfra
uv run pyinfra --dry --use-sudo-password inventory.py run.py   # preview
uv run pyinfra -y --use-sudo-password inventory.py run.py      # apply
```

To run only specific features:

```bash
PYINFRA_FEATURES=10_base,30_services uv run pyinfra -y --use-sudo-password inventory.py run.py
```

Use one tool per machine. Both write the same files, but with a different
"Managed by" header, so alternating them rewrites those files every run.
The Ansible fallback:

```bash
cd ~/arch-config/ansible
ansible-playbook -i inventory setup.yml --limit "$(hostname)" --ask-become-pass
```

### Remote wake and LUKS unlock (Thor)

`pyinfra/deploys/55_remote_unlock` (on with `remote_unlock_enabled: true`):
a udev `.link` (`/etc/systemd/network/50-wake-on-lan.link`) turns on
magic-packet Wake-on-LAN, and the initramfs runs an SSH
server on port 2222 (LAN only, DHCP, no tailnet) that only asks for the LUKS
passphrase. Allowed keys: `remote_unlock_authorized_keys` (ed25519 only).
In the UEFI setup, enable Wake on LAN / "Power on by PCI-E" and disable ErP.

From the Raspberry Pi (log in with `ssh -A` so the laptop key is forwarded):

```bash
wakeonlan <Thor MAC>               # from suspend or powered off
ssh -p 2222 root@<Thor LAN IP>     # powered off only: type the LUKS passphrase
```

The initramfs has its own host key, so it gets its own `[host]:2222` entry in
`known_hosts`. Fingerprint, on Thor: `sudo tinysshd-printkey /etc/tinyssh/sshkeydir | ssh-keygen -lf -`.

### Remote desktop (Thor, from Freya)

`pyinfra/deploys/85_remote_desktop` (on with `remote_desktop_enabled: true`):
wayvnc shares Thor's running Hyprland session on Thor's tailnet IP, port 5900.
Only the tailnet nodes in `remote_desktop_allowed_peers` get through the
nftables guard. Login is Thor's user password (PAM), encrypted with RSA-AES.

```bash
vncviewer thor:5900     # on Freya (tigervnc); accept the server key on first connect
```

---

## CI: fresh-install test

`.github/workflows/fresh-install.yml` checks that a clean machine can be set up
from this repo, and that setting it up again changes nothing. It runs on pull
requests, on pushes to `main`, weekly (to catch AUR and Arch changes) and on
demand.

It boots the official Arch cloud image in QEMU (`ci/start-vm.sh`), upgrades
and reboots it, then runs the real `install.sh` twice as user `ci` over SSH,
with `PROVISIONER=pyinfra` (the default). The second run must change nothing and
fail nothing (`ci/assert-pyinfra-idempotent.sh`). The Ansible fallback is covered by the syntax check and script tests
in the quick job (`ci/assert-idempotent.sh` checks an Ansible run the same way).
Before the second run, `ci/freeze-repos.sh` pins pacman to the first run's
package databases, so packages released in between do not count as changes.

Run it locally (unprivileged QEMU, needs `/dev/kvm`, `qemu` and `genisoimage`;
about 40 minutes):

```bash
ci/fresh-install.sh          # logs in ./ci-logs, VM files in ~/.cache/arch-config-ci
scripts/test-ci-vm.sh        # only check that the VM comes up as a normal machine
```

The CI machine is the inventory host `ci`. Playbook differences from a real
machine live only in `ansible/host_vars/ci.yml`; today that is
`secureboot_enabled: false` (the VM has no Secure Boot). The test harness adds
its own: user `ci` has passwordless sudo (so no become password is asked),
commands run with `TERM=linux`, the image is upgraded and rebooted before the
first run, and the repos are frozen before the second.

## CI: ISO install test (LUKS and Secure Boot)

`.github/workflows/iso-install.yml` installs a machine the way a real one is
installed and checks the parts the cloud image can't: `pre-install.sh`, the
UKI boot with LUKS, and `50_secureboot`. It runs weekly, on manual dispatch,
and on pushes and PRs that touch the boot path (`pre-install.sh`,
`install.sh`, the Secure Boot code, `ci/`).

`ci/iso-install.sh` boots the current Arch ISO in a UEFI VM (QEMU q35, OVMF
Secure Boot firmware in Setup Mode, `ci/start-iso-vm.sh`), sets up the disk
as the `pre-install.sh` header describes (`ci/iso/disk-setup.sh`, CI only),
runs `pre-install.sh` without prompts and boots the installed disk. The LUKS
passphrase is typed over the serial console (`ci/iso/unlock-boot.sh`). Then
it runs `install.sh` once (host `ci-uefi`, Secure Boot on), reboots and
checks with `ci/check-secureboot.sh` that Secure Boot is enforcing, every
EFI image is signed and the primary UKI entry booted. Finally it reinstalls
`linux` and checks the same again, so re-signing after a kernel update is
covered.

Run it locally (needs `qemu-base`, `edk2-ovmf`, `cdrtools` or `genisoimage`,
and `socat`; about 30 minutes):

```bash
ci/iso-install.sh            # logs in ./ci-logs, VM files in ~/.cache/arch-config-ci
```

CI-only additions to the installed system (`ci/iso/ci-access.sh`): openssh
with the test's key, passwordless sudo for `ci`, lingering and `jq`. The
idempotency check stays in the fresh-install test.

## pyinfra

`pyinfra/` configures the machine with [pyinfra](https://pyinfra.com). It is
a port of the whole Ansible setup and the default since 2026-12; the Ansible
playbook stays as a fallback (`PROVISIONER=ansible`) and nothing under
`ansible/` depends on pyinfra.

```bash
./install.sh                                   # bootstrap, then the pyinfra deploy
cd pyinfra && uv run pyinfra -y inventory.py run.py      # the deploy alone
PYINFRA_FEATURES=10_base,30_services uv run pyinfra -y inventory.py run.py
uv run pyinfra --dry inventory.py run.py       # show what would change
```

Without `-y`, pyinfra evaluates every check before anything runs. That is
fine on a machine that is already set up (`--dry` is a preview there; it does
not sync the pacman databases), but on a fresh machine some checks look at
things earlier steps create, so always use `-y` there (`install.sh` does).

- `deploys/NN_<feature>/deploy.py`: one feature per Ansible role (plus
  `00_system` for the playbook's pre_tasks), run in numeric order. A feature
  is skipped when `<feature>_enabled` is false in the host data
  (`paperless_ai` is off unless enabled).
- Data comes from the Ansible YAML (`vars/packages.yml`, `host_vars/`, role
  defaults), with Ansible's precedence, so packages and settings are defined
  once.
- `lib/ops.py`: operations pyinfra does not ship, such as file writes checked
  with `visudo`/`nft` first, AUR installs, and the pinned SDDM theme checkout.
- pyinfra is pinned with uv (`pyproject.toml`, `uv.lock`); tests:
  `uv run pytest`.
- `80_t3_code` (pyinfra only; on for Freya and Thor): the
  [T3 Code](https://t3.codes) server as a user service on `127.0.0.1:3773`,
  served over HTTPS on the tailnet only at `https://<host>.vpn.bigli.io:3773`.
  Caddy binds port 3773 of the tailnet IPs and proxies to T3. Headscale cannot
  issue certificates, so lego gets one from Let's Encrypt by DNS-01 at deSEC
  (`t3-code-cert.timer` renews it). The deSEC token comes from 1Password
  (`t3_code_desec_token_op_ref`, read with `op` when `/etc/lego/desec-token`
  is missing; delete that file to rotate it), so `op` must be signed in on the
  first run. Never Funnel or T3 Connect. Afterwards, once per machine: sign in
  to an agent (e.g. `claude auth login`) and pair devices with `t3 pair`. To
  let agents on one machine work on another, turn on Settings → Labs → Linked
  environments on both and run
  `t3 environment link https://<other>.vpn.bigli.io:3773 --pairing-code <code>`.

## Repository structure

```
arch-config/
├── pre-install.sh              # Phase 1: pacstrap + chroot config (run from ISO)
├── install.sh                  # Phase 2: post-boot bootstrap
├── lint-packages.py            # report installed vs declared package drift
├── ci/                         # fresh-install and ISO install tests: QEMU VM harness (see above)
├── pyinfra/                    # system config with pyinfra (default, see above)
├── scripts/                    # local tests and helpers
└── ansible/
    ├── setup.yml               # main playbook
    ├── inventory               # machine list
    ├── vars/
    │   └── packages.yml        # shared defaults (packages, services)
    ├── host_vars/
    │   ├── Thor.yml            # desktop overrides
    │   ├── Freya.yml           # laptop overrides
    │   ├── ci.yml              # CI VM: only the switches CI needs
    │   └── ci-uefi.yml         # ISO install test VM: as ci, with Secure Boot
    ├── tasks/                  # shared task files (multilib check)
    └── roles/
        ├── base/               # pacman packages, locale, timezone, hostname, shell, sudo
        ├── aur/                # paru AUR installs
        ├── services/           # systemd enable/disable (system + user)
        ├── paperless_ai/       # Ollama + paperless-ai, ports limited to lo/tailscale0
        ├── secureboot/         # sbctl key enrollment + UKI signing
        ├── desktop/            # SDDM theme, GTK/cursor settings, input group
        └── chezmoi/            # chezmoi init --apply
```
