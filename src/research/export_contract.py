"""Export the production FastAPI OpenAPI without starting its worker lifespan."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT_SRC = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_SRC))

from api.main import app

if __name__ == "__main__":
    output = ROOT_SRC / "contracts" / "api.openapi.json"
    output.write_text(json.dumps(app.openapi(), indent=2, ensure_ascii=False), encoding="utf-8")
    print("Generated src/contracts/api.openapi.json from the production app")