# Host data comes from data/packages.yml and data/hosts/<hostname>.yml,
# picked by this machine's hostname.
import sys
from pathlib import Path

_here = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_here))

from lib.data import load_host_data  # noqa: E402

globals().update(load_host_data(Path("/etc/hostname").read_text().strip(), _here / "data"))
