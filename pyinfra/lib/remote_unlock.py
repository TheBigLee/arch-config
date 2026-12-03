"""Pure helpers for deploys/55_remote_unlock: Wake-on-LAN and LUKS unlock over SSH.

The initramfs gets systemd-networkd (DHCP on the wired NIC, LAN only) and a
tinysshd on PORT whose only command is systemd-tty-ask-password-agent, so a
login answers the LUKS passphrase prompt and nothing else. Hooks come from the
AUR package mkinitcpio-systemd-extras (sd-network, sd-tinyssh).
"""

import re

PORT = 2222
KEYDIR = "/etc/tinyssh/sshkeydir"
AUTHORIZED_KEYS = "/etc/tinyssh/initramfs_authorized_keys"
NETWORK_DIR = "/etc/initramfs/network"
WOL_LINK = "/etc/systemd/network/50-wake-on-lan.link"
OLD_NM_WOL_CONF = "/etc/NetworkManager/conf.d/wake-on-lan.conf"
HOOKS = ["sd-network", "sd-tinyssh"]

BEGIN = "# BEGIN arch-config remote unlock (pyinfra 55_remote_unlock)"
END = "# END arch-config remote unlock"

_HOOKS_LINE = re.compile(r"^HOOKS=\(([^)]*)\)[ \t]*$", re.M)
_BLOCK = re.compile(rf"\n*^{re.escape(BEGIN)}$.*?^{re.escape(END)}$\n?", re.M | re.S)


def settings_block() -> str:
    return "\n".join(
        [
            BEGIN,
            f"SD_NETWORK_CONFIG={NETWORK_DIR}",
            f"SD_TINYSSH_KEYDIR={KEYDIR}",
            f"SD_TINYSSH_PORT={PORT}",
            f"SD_TINYSSH_AUTHORIZED_KEYS={AUTHORIZED_KEYS}",
            'SD_TINYSSH_COMMAND="systemd-tty-ask-password-agent --query --watch"',
            END,
        ]
    )


def with_remote_unlock(text: str) -> str:
    """mkinitcpio.conf with HOOKS before sd-encrypt and our settings block at
    the end. Idempotent. A drop-in in mkinitcpio.conf.d would be ignored: the
    preset passes -c, which turns drop-ins off."""
    lines = _HOOKS_LINE.findall(text)
    if len(lines) != 1:
        raise ValueError(f"expected exactly one HOOKS=(...) line, found {len(lines)}")
    hooks = [h for h in lines[0].split() if h not in HOOKS]
    if "systemd" not in hooks or "sd-encrypt" not in hooks:
        raise ValueError("remote unlock needs a systemd initramfs (hooks systemd and sd-encrypt)")
    i = hooks.index("sd-encrypt")
    hooks[i:i] = HOOKS
    text = _HOOKS_LINE.sub(lambda _: f"HOOKS=({' '.join(hooks)})", text)
    text = _BLOCK.sub("", text).rstrip("\n")
    return f"{text}\n\n{settings_block()}\n"


def network_unit() -> str:
    # Type=ether: the wired NIC whatever udev names it in the initramfs.
    # ClientIdentifier=mac: same DHCP lease as NetworkManager gets later.
    return """[Match]
Type=ether

[Network]
DHCP=ipv4

[DHCPv4]
ClientIdentifier=mac
"""


def authorized_keys(keys: list[str]) -> str:
    """tinyssh accepts ed25519 only; anything else would be dropped silently
    by sd-tinyssh, so refuse it here."""
    if not keys:
        raise ValueError("remote_unlock_authorized_keys is empty")
    bad = [k for k in keys if not k.startswith("ssh-ed25519 ")]
    if bad:
        raise ValueError(f"tinyssh accepts only ssh-ed25519 keys, not: {bad}")
    return "".join(f"{k.strip()}\n" for k in keys)


def wol_link() -> str:
    """udev .link that arms magic-packet WoL on physical wired NICs at every
    boot. NetworkManager's ethernet.wake-on-lan left Thor's r8169 at
    "Wake-on: d". The first matching .link wins, so it repeats the policies of
    /usr/lib/systemd/network/99-default.link: the NIC keeps its name."""
    return """[Match]
Type=ether
Kind=!*

[Link]
NamePolicy=keep kernel database onboard slot path
AlternativeNamesPolicy=database onboard slot path mac
MACAddressPolicy=persistent
WakeOnLan=magic
"""
