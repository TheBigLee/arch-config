import shutil
import subprocess

import pytest

from lib.remote_desktop import PORT, nft_ruleset, wayvnc_config


def test_wayvnc_config():
    assert wayvnc_config("100.64.0.4", "/k.pem", "ch") == (
        "address=100.64.0.4\n"
        f"port={PORT}\n"
        "enable_auth=true\n"
        "enable_pam=true\n"
        "rsa_private_key_file=/k.pem\n"
        "xkb_layout=ch\n"
    )
    assert "xkb_layout" not in wayvnc_config("100.64.0.4", "/k.pem")


def test_nft_ruleset_allows_only_peers():
    rules = nft_ruleset(["100.64.0.1", "fd7a:115c:a1e0::1"])
    assert f"tcp dport {PORT} ip saddr {{ 100.64.0.1 }} accept" in rules
    assert f"tcp dport {PORT} ip6 saddr {{ fd7a:115c:a1e0::1 }} accept" in rules
    # The drop comes after the accepts.
    assert rules.index(f"tcp dport {PORT} drop") > rules.index("accept")


def test_nft_ruleset_needs_peers():
    with pytest.raises(ValueError, match="no allowed peer"):
        nft_ruleset([])


@pytest.mark.skipif(not shutil.which("nft"), reason="nft not installed")
def test_nft_ruleset_parses(tmp_path):
    f = tmp_path / "rules.nft"
    f.write_text(nft_ruleset(["100.64.0.1", "fd7a:115c:a1e0::1"]))
    out = subprocess.run(["nft", "-c", "-f", str(f)], capture_output=True, text=True)
    if "Operation not permitted" in out.stderr:
        pytest.skip("nft -c needs privileges here")
    assert out.returncode == 0, out.stderr
