"""Enroll custom Secure Boot keys with sbctl and sign the UKIs (Ansible role: secureboot).

Tested by ci/iso-install.sh (UEFI VM, OVMF in Setup Mode, host ci-uefi):
enrollment, enforcement after reboot, and re-signing after a kernel reinstall.

Prerequisite (pre-install.sh): UKIs exist at /efi/EFI/Linux/*.efi.
Afterwards: enable Secure Boot in the UEFI firmware setup. Re-signing after
kernel updates is done by sbctl's mkinitcpio post hook.
"""

from pyinfra.operations import pacman

from lib.ops import secureboot_enroll_and_sign, secureboot_verified

pacman.packages(name="Ensure sbctl is installed", packages=["sbctl"], _sudo=True)
secureboot_enroll_and_sign(name="Enroll keys (Setup Mode only) and sign UKIs", _sudo=True)
secureboot_verified(name="Verify all EFI images are signed", _sudo=True)
