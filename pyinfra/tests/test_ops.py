import getpass
import grp
import os
import subprocess
from pathlib import Path

import pytest
from pyinfra.api.exceptions import OperationError

from lib.ops import (
    aur_script,
    comment_out_nopasswd,
    enable_multilib,
    is_installer_sddm_conf,
    srcinfo_version,
    unsigned_ukis,
    validated_write_script,
)

ME = getpass.getuser()
MY_GROUP = grp.getgrgid(os.getgid()).gr_name


def run(script: str, path_dir: Path | None = None) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    if path_dir:
        env["PATH"] = f"{path_dir}:{env['PATH']}"
    return subprocess.run(["sh", "-c", script], capture_output=True, text=True, env=env)


def test_validated_write_installs_on_valid(tmp_path):
    dest = tmp_path / "f"
    r = run(validated_write_script(str(dest), "a 'b'\n$x\n", "0640", ME, MY_GROUP, "test -s %s"))
    assert r.returncode == 0, r.stderr
    assert dest.read_text() == "a 'b'\n$x\n"
    assert oct(dest.stat().st_mode & 0o777) == "0o640"
    assert list(tmp_path.iterdir()) == [dest]


def test_validated_write_keeps_target_on_invalid(tmp_path):
    dest = tmp_path / "f"
    dest.write_text("old\n")
    r = run(validated_write_script(str(dest), "new\n", "0644", ME, MY_GROUP, "false %s"))
    assert r.returncode != 0
    assert dest.read_text() == "old\n"
    assert list(tmp_path.iterdir()) == [dest]


def stub_bin(tmp_path: Path, paru_rc: int) -> Path:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    # sudo -u <user> -H <cmd...>  ->  <cmd...>
    (bin_dir / "sudo").write_text('#!/bin/sh\nshift 3\nexec "$@"\n')
    (bin_dir / "paru").write_text(
        f'#!/bin/sh\nfor a in "$@"; do echo "[$a]"; done > "{tmp_path}/paru-args"\nexit {paru_rc}\n'
    )
    for f in bin_dir.iterdir():
        f.chmod(0o755)
    return bin_dir


def aur(tmp_path, packages, paru_rc):
    rule = tmp_path / "rule"
    script = aur_script(ME, packages, str(rule), owner=ME, group=MY_GROUP, validate="test -s %s")
    return rule, run(script, stub_bin(tmp_path, paru_rc))


def test_aur_script_removes_rule_on_failure(tmp_path):
    rule, r = aur(tmp_path, ["pkg"], 1)
    assert r.returncode == 1
    assert (tmp_path / "paru-args").exists()
    assert not rule.exists()


def test_aur_script_removes_rule_on_success(tmp_path):
    rule, r = aur(tmp_path, ["pkg"], 0)
    assert r.returncode == 0, r.stderr
    assert not rule.exists()


def test_aur_script_quotes_packages(tmp_path):
    _, r = aur(tmp_path, ["a b", "c"], 0)
    assert r.returncode == 0, r.stderr
    args = (tmp_path / "paru-args").read_text().splitlines()
    assert args == ["[-S]", "[--needed]", "[--noconfirm]", "[a b]", "[c]"]


def test_aur_script_rule_content(tmp_path):
    bin_dir = stub_bin(tmp_path, 0)
    (bin_dir / "paru").write_text(f'#!/bin/sh\ncat "{tmp_path}/rule" > "{tmp_path}/seen"\n')
    script = aur_script(
        ME, ["p"], str(tmp_path / "rule"), owner=ME, group=MY_GROUP, validate="true %s"
    )
    assert run(script, bin_dir).returncode == 0
    assert (tmp_path / "seen").read_text() == f"{ME} ALL=(root) NOPASSWD: /usr/bin/pacman\n"


PACMAN_CONF = """[extra]
Include = /etc/pacman.d/mirrorlist

#[multilib]
#Include = /etc/pacman.d/mirrorlist
"""


def test_enable_multilib():
    assert enable_multilib(PACMAN_CONF).endswith(
        "\n[multilib]\nInclude = /etc/pacman.d/mirrorlist\n"
    )


def test_enable_multilib_idempotent():
    once = enable_multilib(PACMAN_CONF)
    assert enable_multilib(once) == once


def test_enable_multilib_leaves_testing_alone():
    text = "#[multilib-testing]\n#Include = /etc/pacman.d/mirrorlist\n"
    assert enable_multilib(text) == text


def test_comment_out_nopasswd():
    text = "root ALL=(ALL:ALL) ALL\n%wheel ALL=(ALL:ALL) NOPASSWD: ALL\n"
    assert (
        comment_out_nopasswd(text)
        == "root ALL=(ALL:ALL) ALL\n# %wheel ALL=(ALL:ALL) NOPASSWD: ALL\n"
    )
    assert comment_out_nopasswd(comment_out_nopasswd(text)) == comment_out_nopasswd(text)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("[Theme]\nCurrent=simple_sddm_2\n[General]\nInputMethod=qtvirtualkeyboard\n", True),
        ("\n[Theme]\n  Current=simple_sddm_2\n\n[General]\nInputMethod=qtvirtualkeyboard", True),
        (
            "[Theme]\nCurrent=simple_sddm_2\n[General]\nInputMethod=qtvirtualkeyboard\nNumlock=on\n",
            False,
        ),
        ("", False),
    ],
)
def test_is_installer_sddm_conf(text, expected):
    assert is_installer_sddm_conf(text) is expected


def test_srcinfo_version():
    srcinfo = "pkgbase = kharon\n\tpkgdesc = x\n\tpkgver = 1.2.3\n\tpkgrel = 4\n\tepoch = 0\n"
    assert srcinfo_version(srcinfo) == "1.2.3-4"


def test_srcinfo_version_with_epoch():
    srcinfo = "pkgbase = k\n\tpkgver = 1.2.3\n\tpkgrel = 1\n\tepoch = 2\n"
    assert srcinfo_version(srcinfo) == "2:1.2.3-1"


def test_unsigned_ukis():
    out = (
        "Verifying file database and EFI images in /efi...\n"
        "✗ /efi/EFI/Linux/arch-linux.efi is not signed\n"
        "✓ /efi/EFI/BOOT/BOOTX64.EFI is signed\n"
        "✗ /efi/EFI/systemd/systemd-bootx64.efi is not signed\n"
        "✗ /efi/EFI/Linux/arch-linux-lts.efi is not signed\n"
    )
    assert unsigned_ukis(out) == [
        "/efi/EFI/Linux/arch-linux.efi",
        "/efi/EFI/Linux/arch-linux-lts.efi",
    ]


def test_assert_multilib():
    from lib.ops import assert_multilib

    assert_multilib("core\nextra\nmultilib\n")
    with pytest.raises(
        OperationError, match=r"multilib repository is not enabled in /etc/pacman.conf"
    ):
        assert_multilib("core\nextra\nmultilib-testing\n")


def test_nft_ruleset_text():
    from lib.ops import nft_ruleset

    assert nft_ruleset([3000, 11434]) == (
        "#!/usr/bin/nft -f\n"
        "# Managed by pyinfra (paperless_ai).\n"
        "# Separate table so it never touches Docker's or Tailscale's rules.\n"
        "# The leading create/delete pair makes reloading idempotent.\n"
        "table inet local_guard\n"
        "delete table inet local_guard\n"
        "table inet local_guard {\n"
        "  chain input {\n"
        "    type filter hook input priority filter; policy accept;\n"
        '    tcp dport { 3000, 11434 } iifname != { "lo", "tailscale0" } drop\n'
        "  }\n"
        "}\n"
    )


def test_validated_write_replaces_by_rename(tmp_path):
    # `install` unlinks the target before writing it; a crash in between
    # leaves /etc/sudoers missing. The write must be a rename in one dir.
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "install").write_text("#!/bin/sh\nexit 99\n")
    (bin_dir / "install").chmod(0o755)
    dest = tmp_path / "f"
    dest.write_text("old\n")
    r = run(validated_write_script(str(dest), "new\n", "0440", ME, MY_GROUP, None), bin_dir)
    assert r.returncode == 0, r.stderr
    assert dest.read_text() == "new\n"
    assert oct(dest.stat().st_mode & 0o777) == "0o440"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["bin", "f"]


def test_aur_to_install():
    from lib.ops import aur_to_install

    outdated = "foo-bin 1.0-1 -> 1.1-1\nnot-listed 2-1 -> 3-1\n"
    assert aur_to_install(["foo-bin", "bar", "baz"], {"foo-bin", "baz"}, outdated) == [
        "foo-bin",
        "bar",
    ]
    assert aur_to_install(["baz"], {"baz"}, "") == []


def stub_pacman(tmp_path: Path, sync_rc: int, pending: str) -> Path:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "pacman").write_text(
        "#!/bin/sh\n"
        f'case "$1" in -Sy) exit {sync_rc} ;; -Qu) printf %s "{pending}"; '
        f'[ -n "{pending}" ] || exit 1 ;; esac\n'
    )
    (bin_dir / "pacman").chmod(0o755)
    return bin_dir


def test_upgrade_check_fails_when_sync_fails(tmp_path):
    from lib.ops import UPGRADE_CHECK

    assert run(UPGRADE_CHECK, stub_pacman(tmp_path, 1, "")).returncode != 0


def test_upgrade_check_nothing_pending(tmp_path):
    from lib.ops import UPGRADE_CHECK

    r = run(UPGRADE_CHECK, stub_pacman(tmp_path, 0, ""))
    assert (r.returncode, r.stdout) == (0, "")


def test_upgrade_commands():
    from lib.ops import upgrade_commands

    # Not executing (--dry, or the change check of a run without -y): never
    # sync the databases, just show the full upgrade.
    assert upgrade_commands(None) == ["pacman -Syu --noconfirm"]
    assert upgrade_commands("") == []
    assert upgrade_commands("linux 6.1-1 -> 6.2-1\n") == ["pacman -Su --noconfirm"]


def test_paperless_daemon_reload_only_on_change():
    # systemd.service(daemon_reload=True) reloads on every run, so the feature
    # would never be idempotent: one daemon_reload, only after a unit changed.
    import ast

    tree = ast.parse((Path(__file__).parents[1] / "deploys/40_paperless_ai/deploy.py").read_text())
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call)]

    def name(c):
        return ast.unparse(c.func)

    for c in calls:
        if name(c) == "systemd.service":
            assert "daemon_reload" not in {k.arg for k in c.keywords}
    reloads = [c for c in calls if name(c) == "systemd.daemon_reload"]
    assert len(reloads) == 1
    assert "_if" in {k.arg for k in reloads[0].keywords}


FUNNEL_STATUS = """{
  "TCP": {"3773": {"HTTP": true}},
  "Web": {"freya.vpn.bigli.io:3773": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:3773"}}}},
  "AllowFunnel": {"freya.vpn.bigli.io:3773": true}
}"""


def test_tailscale_funnel_on():
    from lib.ops import tailscale_funnel_on

    assert tailscale_funnel_on(FUNNEL_STATUS, 3773) is True
    assert tailscale_funnel_on(FUNNEL_STATUS, 8443) is False
    assert tailscale_funnel_on("", 3773) is False


# ---------------------------------------------------------------- t3 https

T3_DOMAIN = "thor.vpn.bigli.io"


def test_caddyfile_main_has_no_default_site():
    # The package default serves a file server on :80 of every interface.
    from lib.t3_https import caddyfile_main

    text = caddyfile_main()
    assert "http://" not in text
    assert "file_server" not in text
    assert 'admin "unix//run/caddy/admin.socket"' in text
    assert "auto_https disable_redirects" in text
    assert text.rstrip().endswith("import /etc/caddy/conf.d/*")


def test_caddy_site_binds_tailnet_ips_only():
    from lib.t3_https import caddy_site

    text = caddy_site(T3_DOMAIN, ["100.64.0.4", "fd7a:115c:a1e0::4"], 3773, "127.0.0.1:3773")
    assert text.splitlines()[1] == "https://thor.vpn.bigli.io:3773 {"
    assert "\tbind 100.64.0.4 fd7a:115c:a1e0::4\n" in text
    assert (
        "\ttls /etc/caddy/tls/thor.vpn.bigli.io.crt /etc/caddy/tls/thor.vpn.bigli.io.key\n" in text
    )
    assert "\treverse_proxy 127.0.0.1:3773\n" in text


def test_caddy_site_refuses_without_tailnet_ips():
    # Without a bind line Caddy would listen on every interface.
    from lib.t3_https import caddy_site

    with pytest.raises(ValueError):
        caddy_site(T3_DOMAIN, [], 3773, "127.0.0.1:3773")


def test_cert_deploy_script_key_readable_by_caddy_only():
    from lib.t3_https import cert_deploy_script

    text = cert_deploy_script(T3_DOMAIN)
    assert (
        "install -m 0640 -o root -g caddy /var/lib/lego/certificates/thor.vpn.bigli.io.key"
        " /etc/caddy/tls/thor.vpn.bigli.io.key" in text
    )
    assert "set -eu" in text


def test_cert_service_uses_lego5_run_with_token_file():
    from lib.t3_https import cert_service

    text = cert_service(T3_DOMAIN)
    assert "Environment=DESEC_TOKEN_FILE=/etc/lego/desec-token\n" in text
    assert (
        "ExecStart=/usr/bin/lego run --accept-tos --dns desec --domains thor.vpn.bigli.io"
        " --dns.resolvers ns1.desec.io:53 --dns.resolvers ns2.desec.org:53"
        " --dns.propagation.wait 3m"
        " --path /var/lib/lego --deploy-hook /usr/local/lib/arch-config/t3-code-cert-deploy\n"
    ) in text
    assert "DESEC_TOKEN=" not in text


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        ("", []),
        ("{}", []),
        (
            '{"TCP": {"3773": {"HTTP": true}}, "Web": {"thor.vpn.bigli.io:3773":'
            ' {"Handlers": {"/": {"Proxy": "http://127.0.0.1:3773"}}}}}',
            ["tailscale serve --http=3773 off"],
        ),
        ('{"TCP": {"3773": {"TCPForward": "127.0.0.1:3773"}}}', ["tailscale serve --tcp=3773 off"]),
        ('{"TCP": {"8443": {"TCPForward": "127.0.0.1:8443"}}}', []),
    ],
)
def test_tailscale_serve_off_commands(status, expected):
    from lib.t3_https import tailscale_serve_off_commands

    assert tailscale_serve_off_commands(status, 3773) == expected
