# Host data comes from the Ansible YAML, picked by this machine's hostname,
# like `ansible-playbook --limit "$(cat /etc/hostname)"` in install.sh.
import sys
from pathlib import Path

_here = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_here))

from lib.data import load_host_data  # noqa: E402

globals().update(
    load_host_data(Path("/etc/hostname").read_text().strip(), _here.parent / "ansible")
)
