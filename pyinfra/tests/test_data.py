from pathlib import Path

import pytest
import yaml

from lib.data import load_host_data
from lib.features import enabled_features

PYINFRA = Path(__file__).resolve().parents[1]
DATA = PYINFRA / "data"
HOSTS = sorted(p.stem for p in (DATA / "hosts").glob("*.yml"))


def test_unknown_host_names_known_hosts():
    with pytest.raises(ValueError, match=r"Freya, Thor, ci, ci-uefi"):
        load_host_data("nope", DATA)


def make_data(tmp_path: Path, shared=None, host=None) -> Path:
    (tmp_path / "hosts").mkdir()
    (tmp_path / "packages.yml").write_text(yaml.safe_dump(shared or {"p": 1}))
    (tmp_path / "hosts/h.yml").write_text(yaml.safe_dump(host or {}))
    return tmp_path


def test_host_beats_shared(tmp_path):
    d = load_host_data("h", make_data(tmp_path, shared={"x": "shared"}, host={"x": "host"}))
    assert d["x"] == "host"


def test_shared_kept_when_host_silent(tmp_path):
    d = load_host_data("h", make_data(tmp_path, shared={"x": "shared"}, host={"y": 1}))
    assert d["x"] == "shared"
    assert d["y"] == 1


def test_hostname_key(tmp_path):
    assert load_host_data("h", make_data(tmp_path))["hostname_key"] == "h"


@pytest.mark.parametrize("host", HOSTS)
def test_real_host_loads(host):
    data = load_host_data(host, DATA)
    assert data["hostname"] == host
    assert data["pacman_packages"]


def features_for(host: str) -> list[str]:
    paths = enabled_features(PYINFRA / "deploys", load_host_data(host, DATA))
    return [p.parent.name for p in paths]


# The ci VM (SeaBIOS, no EFI) skips Secure Boot; every other host runs it.
@pytest.mark.parametrize(
    "host, secureboot", [("ci", False), ("ci-uefi", True), ("Freya", True), ("Thor", True)]
)
def test_secureboot_per_host(host, secureboot, monkeypatch):
    monkeypatch.delenv("PYINFRA_FEATURES", raising=False)
    assert ("50_secureboot" in features_for(host)) is secureboot


def test_ci_runs_desktop_and_chezmoi(monkeypatch):
    monkeypatch.delenv("PYINFRA_FEATURES", raising=False)
    assert {"60_desktop", "70_chezmoi"} <= set(features_for("ci"))
