from lib.ops import efi_bootnums, without_fallback_preset

PRESET = """ALL_config="/etc/mkinitcpio.conf"
ALL_kver="/boot/vmlinuz-linux"

PRESETS=('default' 'fallback')

# UKI output paths on the EFI partition
default_uki="/efi/EFI/Linux/arch-linux.efi"
default_options="--splash /usr/share/systemd/bootctl/splash-arch.bmp"

fallback_uki="/efi/EFI/Linux/arch-linux-fallback.efi"
fallback_options="-S autodetect"
"""

EFIBOOTMGR = """BootCurrent: 0000
BootOrder: 0000,0001,0002
Boot0000* Arch Linux\tHD(1,GPT,x)/EFI\\Linux\\arch-linux.efi
Boot0001* Windows Boot Manager\tHD(1,GPT,x)/\\EFI\\Microsoft\\Boot\\bootmgfw.efi
Boot0002* Arch Linux (fallback)\tHD(1,GPT,x)/EFI\\Linux\\arch-linux-fallback.efi
Boot000A  Arch Linux (fallback)\tHD(1,GPT,x)/EFI\\Linux\\arch-linux-fallback.efi
"""


def test_without_fallback_preset():
    out = without_fallback_preset(PRESET)
    assert "PRESETS=('default')\n" in out
    assert "fallback" not in out
    assert out.endswith('default_options="--splash /usr/share/systemd/bootctl/splash-arch.bmp"\n')
    assert without_fallback_preset(out) == out


def test_efi_bootnums():
    assert efi_bootnums(EFIBOOTMGR, "Arch Linux (fallback)") == ["0002", "000A"]
    assert efi_bootnums(EFIBOOTMGR, "Arch Linux") == ["0000"]
    assert efi_bootnums(EFIBOOTMGR, "Ubuntu") == []
