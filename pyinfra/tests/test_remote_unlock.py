import pytest

from lib.remote_unlock import BEGIN, END, authorized_keys, settings_block, with_remote_unlock

CONF = """MODULES=(nvidia)
# HOOKS=(base udev)
HOOKS=(base systemd plymouth autodetect block keyboard sd-vconsole sd-encrypt lvm2 filesystems)
#COMPRESSION="zstd"
"""


def hooks_line(text):
    return next(line for line in text.splitlines() if line.startswith("HOOKS="))


def test_inserts_hooks_before_sd_encrypt():
    out = with_remote_unlock(CONF)
    assert hooks_line(out) == (
        "HOOKS=(base systemd plymouth autodetect block keyboard sd-vconsole "
        "sd-network sd-tinyssh sd-encrypt lvm2 filesystems)"
    )
    assert "# HOOKS=(base udev)" in out
    assert out.endswith(f"\n\n{settings_block()}\n")


def test_idempotent():
    once = with_remote_unlock(CONF)
    assert with_remote_unlock(once) == once


def test_replaces_stale_block_and_misplaced_hooks():
    stale = CONF.replace("sd-encrypt", "sd-tinyssh sd-encrypt sd-network")
    stale += f"\n{BEGIN}\nSD_TINYSSH_PORT=22\n{END}\n"
    assert with_remote_unlock(stale) == with_remote_unlock(CONF)


def test_needs_systemd_initramfs():
    with pytest.raises(ValueError, match="systemd initramfs"):
        with_remote_unlock("HOOKS=(base udev encrypt lvm2 filesystems)\n")


def test_needs_one_hooks_line():
    with pytest.raises(ValueError, match="found 2"):
        with_remote_unlock("HOOKS=(systemd sd-encrypt)\nHOOKS=(systemd sd-encrypt)\n")


def test_authorized_keys():
    assert authorized_keys(["ssh-ed25519 AAAA a@b "]) == "ssh-ed25519 AAAA a@b\n"
    with pytest.raises(ValueError, match="only ssh-ed25519"):
        authorized_keys(["ssh-rsa AAAA a@b"])
    with pytest.raises(ValueError, match="empty"):
        authorized_keys([])


def test_wol_link_keeps_default_naming():
    """The WoL .link replaces 99-default.link for the NIC, so it must carry the
    same naming policies, or the NIC could be renamed."""
    from pathlib import Path

    from lib.remote_unlock import wol_link

    default = Path("/usr/lib/systemd/network/99-default.link")
    if not default.is_file():
        pytest.skip("no systemd 99-default.link on this machine")
    want = [
        line
        for line in default.read_text().splitlines()
        if line.split("=")[0] in ("NamePolicy", "AlternativeNamesPolicy", "MACAddressPolicy")
    ]
    have = wol_link().splitlines()
    assert want and all(line in have for line in want)
    assert "WakeOnLan=magic" in have
