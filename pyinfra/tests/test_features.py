from pathlib import Path

import pytest

from lib.features import enabled_features, needs_tailnet


@pytest.fixture
def deploys(tmp_path: Path) -> Path:
    for name in ["50_secureboot", "00_system", "40_paperless_ai", "10_base"]:
        (tmp_path / name).mkdir()
        (tmp_path / name / "deploy.py").write_text("")
    return tmp_path


def names(paths):
    return [p.parent.name for p in paths]


def test_order_and_defaults(deploys, monkeypatch):
    monkeypatch.delenv("PYINFRA_FEATURES", raising=False)
    assert names(enabled_features(deploys, {})) == ["00_system", "10_base", "50_secureboot"]


def test_switch_on_and_off(deploys, monkeypatch):
    monkeypatch.delenv("PYINFRA_FEATURES", raising=False)
    data = {"secureboot_enabled": False, "paperless_ai_enabled": True}
    assert names(enabled_features(deploys, data)) == ["00_system", "10_base", "40_paperless_ai"]


def test_env_filter(deploys, monkeypatch):
    monkeypatch.setenv("PYINFRA_FEATURES", "10_base,00_system")
    assert names(enabled_features(deploys, {})) == ["00_system", "10_base"]


def test_env_filter_keeps_switch(deploys, monkeypatch):
    monkeypatch.setenv("PYINFRA_FEATURES", "40_paperless_ai")
    assert names(enabled_features(deploys, {})) == []


def test_env_filter_unknown_raises(deploys, monkeypatch):
    monkeypatch.setenv("PYINFRA_FEATURES", "99_nope")
    with pytest.raises(ValueError, match="99_nope"):
        enabled_features(deploys, {})


def test_t3_code_off_by_default(tmp_path, monkeypatch):
    monkeypatch.delenv("PYINFRA_FEATURES", raising=False)
    (tmp_path / "80_t3_code").mkdir()
    (tmp_path / "80_t3_code" / "deploy.py").write_text("")
    assert enabled_features(tmp_path, {}) == []
    assert names(enabled_features(tmp_path, {"t3_code_enabled": True})) == ["80_t3_code"]


def test_unifi_os_off_by_default(tmp_path, monkeypatch):
    monkeypatch.delenv("PYINFRA_FEATURES", raising=False)
    (tmp_path / "90_unifi_os").mkdir()
    (tmp_path / "90_unifi_os" / "deploy.py").write_text("")
    assert enabled_features(tmp_path, {}) == []
    assert names(enabled_features(tmp_path, {"unifi_os_enabled": True})) == ["90_unifi_os"]


def test_needs_tailnet(tmp_path: Path):
    assert needs_tailnet(tmp_path / "85_remote_desktop" / "deploy.py")
    assert not needs_tailnet(tmp_path / "80_t3_code" / "deploy.py")
    assert not needs_tailnet(tmp_path / "10_base" / "deploy.py")
