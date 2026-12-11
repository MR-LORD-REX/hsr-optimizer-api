"""Verify generated Fribbels icon URLs refer to assets in the pinned submodule."""
import json
from pathlib import Path

SRC = Path(__file__).resolve().parents[1]
urls = set()


def walk(value):
    if isinstance(value, dict):
        for child in value.values():
            walk(child)
    elif isinstance(value, list):
        for child in value:
            walk(child)
    elif isinstance(value, str) and value.startswith("https://raw.githubusercontent.com/fribbels/hsr-optimizer/"):
        urls.add(value)


for file in (SRC / "http/res").glob("*.json"):
    walk(json.loads(file.read_text(encoding="utf-8")))
missing = [url for url in urls if not (SRC.parent / "hsr-optimizer/public" / url.split("/public/")[1]).is_file()]
sets = json.loads((SRC / "http/res/availableSets.json").read_text(encoding="utf-8"))["body"]["sets"]
report = {"uniqueFribbelsAssetUrls": len(urls), "missing": missing, "sets": len(sets),
    "teammateSelectableSets": sum(row["teammateSelectable"] for row in sets),
    "teammateSetOptions": sum(len(row["teammateOptions"]) for row in sets)}
print(json.dumps(report, indent=2))
assert not missing
