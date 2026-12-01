# Entry point: uv run pyinfra -y inventory.py run.py
# Includes every enabled deploys/NN_<feature>/deploy.py in order.
import sys
from pathlib import Path

from pyinfra import host, local

_here = Path(__file__).resolve().parent
sys.path.insert(0, str(_here))

from lib.features import enabled_features  # noqa: E402

for deploy in enabled_features(_here / "deploys", host.data.dict()):
    local.include(str(deploy))
