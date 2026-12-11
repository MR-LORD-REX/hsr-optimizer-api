"""Use an installed hoyo-py, or the user's sibling checkout during local development."""
import os
import sys
from pathlib import Path

src = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(src))
local_hoyo = Path(os.environ.get("HOYO_PY_SOURCE", "C:/VS-code/hoyo-py/src"))
if local_hoyo.exists():
    sys.path.insert(0, str(local_hoyo))
