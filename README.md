# Arch-config

Reproducible Arch Linux setup for two machines:

| Machine | Hardware |
|---------|----------|
| **Thor** | Desktop, Nvidia RTX 4080 |
| **Freya** | Lenovo ThinkPad X1 |

## Overview

Four layers, each with a clear scope:

```
pre-install.sh      Run once from Arch ISO — pacstrap + chroot config
install.sh          Run once after first boot — wires everything together
ansible/            Idempotent system config — re-run any time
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
# Edit the variables at the top (LUKS_PART, EFI_PART, LVM_VG, HOSTNAME, USERNAME, ...)
vim pre-install.sh
bash pre-install.sh
```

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
| Run Ansible | `ansible-playbook -i inventory setup.yml --limit $(hostname)` — includes `chezmoi init --apply` |
| Run Hyprland installer | Interactive — see note below |

> **Hyprland installer note:** The [Arch-Hyprland](https://github.com/LinuxBeginnings/Arch-Hyprland)
> installer uses whiptail dialogs. When the options checklist appears, refer to
> `~/Arch-Hyprland/preset.conf` — Ansible writes this file with the right ON/OFF
> values for your machine.

---

### 3. Enable Secure Boot

After `install.sh` completes, the `secureboot` Ansible role will have:
- Generated custom Secure Boot keys with `sbctl`
- Enrolled them (including Microsoft CA for hardware firmware compatibility)
- Signed all UKIs in `/efi/EFI/Linux/`

Reboot into UEFI firmware setup and **enable Secure Boot**.

To verify afterwards:

```bash
sbctl status      # should show: Secure Boot enabled, Setup Mode off
sbctl verify      # all files should show ✓
```

From this point on, sbctl's mkinitcpio post hook re-signs the UKIs automatically whenever they are rebuilt (e.g. kernel update).

---

## Adding a new machine

**1.** Add it to `ansible/inventory`:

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

hyprland_option_overrides:
  bluetooth: "OFF"
  nvidia: "OFF"
```

**3.** Run `pre-install.sh` on the new machine with `HOSTNAME=NewHost`, then `install.sh`.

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

### Re-running Ansible

Ansible is idempotent — safe to re-run any time to drift back to desired state:

```bash
cd ~/arch-config/ansible
ansible-playbook -i inventory setup.yml --limit "$(hostname)" --ask-become-pass
```

To run only specific roles:

```bash
ansible-playbook -i inventory setup.yml --limit "$(hostname)" --tags services --ask-become-pass
```

---

## Repository structure

```
arch-config/
├── pre-install.sh              # Phase 1: pacstrap + chroot config (run from ISO)
├── install.sh                  # Phase 2: post-boot bootstrap
├── lint-packages.py            # report installed vs declared package drift
└── ansible/
    ├── setup.yml               # main playbook
    ├── inventory               # machine list
    ├── vars/
    │   └── packages.yml        # shared defaults (packages, services, hyprland options)
    ├── host_vars/
    │   ├── Thor.yml            # desktop overrides
    │   └── Freya.yml           # laptop overrides
    └── roles/
        ├── base/               # pacman packages, locale, timezone, hostname, shell, sudo
        ├── aur/                # paru AUR installs
        ├── services/           # systemd enable/disable (system + user)
        ├── paperless_ai/       # Ollama + paperless-ai, ports limited to lo/tailscale0
        ├── secureboot/         # sbctl key enrollment + UKI signing
        ├── hyprland/           # clones Arch-Hyprland, writes preset.conf
        └── chezmoi/            # chezmoi init --apply
```
