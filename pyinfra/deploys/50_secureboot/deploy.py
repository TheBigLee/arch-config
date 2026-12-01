"""Enroll custom Secure Boot keys with sbctl and sign the UKIs (Ansible role: secureboot).

UNTESTED BY CI: the CI VM boots without EFI (secureboot_enabled: false).
Review before running on hardware.

Prerequisite (pre-install.sh): UKIs exist at /efi/EFI/Linux/*.efi.
Afterwards: enable Secure Boot in the UEFI firmware setup. Re-signing after
kernel updates is done by sbctl's mkinitcpio post hook.
"""

from pyinfra.operations import pacman

from lib.ops import secureboot_enroll_and_sign, secureboot_verified

pacman.packages(name="Ensure sbctl is installed", packages=["sbctl"], _sudo=True)
secureboot_enroll_and_sign(name="Enroll keys (Setup Mode only) and sign UKIs", _sudo=True)
secureboot_verified(name="Verify all EFI images are signed", _sudo=True)
