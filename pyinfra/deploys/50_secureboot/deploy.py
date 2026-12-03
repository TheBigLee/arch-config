"""Enroll custom Secure Boot keys with sbctl and sign the UKIs (Ansible role: secureboot).

Tested by ci/iso-install.sh (UEFI VM, OVMF in Setup Mode, host ci-uefi):
enrollment, enforcement after reboot, and re-signing after a kernel reinstall.

Prerequisite (pre-install.sh): UKIs exist at /efi/EFI/Linux/*.efi.
Afterwards: enable Secure Boot in the UEFI firmware setup. Re-signing after
kernel updates is done by sbctl's mkinitcpio post hook.

uki_fallback: false (host data) drops the fallback UKI and its boot entry, for
an ESP too small for two UKIs (Thor: 512M ESP, ~265M per UKI with Nvidia).
"""

from pyinfra import host
from pyinfra.operations import files, pacman

from lib.ops import (
    edit_file,
    efi_boot_entries_absent,
    secureboot_enroll_and_sign,
    secureboot_verified,
    without_fallback_preset,
)

root = {"_sudo": True}

if not host.data.get("uki_fallback", True):
    edit_file(
        name="Build only the default UKI (no fallback)",
        path="/etc/mkinitcpio.d/linux.preset",
        transform=without_fallback_preset,
        **root,
    )
    files.file(
        name="Remove the fallback UKI",
        path="/efi/EFI/Linux/arch-linux-fallback.efi",
        present=False,
        **root,
    )
    efi_boot_entries_absent(
        name="Remove the fallback UEFI boot entry", label="Arch Linux (fallback)", **root
    )

pacman.packages(name="Ensure sbctl is installed", packages=["sbctl"], **root)
secureboot_enroll_and_sign(name="Enroll keys (Setup Mode only) and sign UKIs", **root)
secureboot_verified(name="Verify all EFI images are signed", **root)
