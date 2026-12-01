import json
import os
import subprocess
from pathlib import Path

import pytest
import yaml

from lib.data import load_host_data

ANSIBLE = Path(__file__).resolve().parents[2] / "ansible"


def ansible_values(host: str, keys: list[str]) -> dict:
    out = subprocess.run(
        [
            "ansible-playbook",
            "-i",
            str(ANSIBLE / "inventory"),
            str(Path(__file__).parent / "dump_vars.yml"),
            "--limit",
            host,
            "-e",
            json.dumps({"dump_keys": keys}),
        ],
        capture_output=True,
        text=True,
        check=True,
        env={**os.environ, "ANSIBLE_STDOUT_CALLBACK": "json"},
    ).stdout
    result = json.loads(out)["plays"][0]["tasks"][0]["hosts"][host]["msg"]
    return json.loads(result) if isinstance(result, str) else result


@pytest.mark.parametrize("host", ["Freya", "Thor", "ci"])
def test_matches_ansible(host):
    data = load_host_data(host, ANSIBLE)
    play_keys = list(yaml.safe_load((ANSIBLE / "vars/packages.yml").read_text()))
    host_keys = list(yaml.safe_load((ANSIBLE / f"host_vars/{host}.yml").read_text()))
    keys = play_keys + host_keys
    assert ansible_values(host, keys) == {k: data[k] for k in keys}
    for defaults in ANSIBLE.glob("roles/*/defaults/main.yml"):
        for k, v in yaml.safe_load(defaults.read_text()).items():
            if k not in keys:
                assert data[k] == v


def test_unknown_host_names_known_hosts():
    with pytest.raises(ValueError, match=r"Freya, Thor, ci"):
        load_host_data("nope", ANSIBLE)


def make_ansible(tmp_path: Path, defaults=None, host=None, play=None) -> Path:
    (tmp_path / "roles/r/defaults").mkdir(parents=True)
    (tmp_path / "host_vars").mkdir()
    (tmp_path / "vars").mkdir()
    (tmp_path / "roles/r/defaults/main.yml").write_text(yaml.safe_dump(defaults or {}))
    (tmp_path / "host_vars/h.yml").write_text(yaml.safe_dump(host or {}))
    (tmp_path / "vars/packages.yml").write_text(yaml.safe_dump(play or {"p": 1}))
    return tmp_path


def test_host_vars_beat_role_defaults(tmp_path):
    d = load_host_data("h", make_ansible(tmp_path, defaults={"x": "default"}, host={"x": "host"}))
    assert d["x"] == "host"


def test_vars_files_beat_host_vars(tmp_path):
    d = load_host_data("h", make_ansible(tmp_path, host={"x": "host"}, play={"x": "play"}))
    assert d["x"] == "play"


def test_hostname_key(tmp_path):
    assert load_host_data("h", make_ansible(tmp_path))["hostname_key"] == "h"
