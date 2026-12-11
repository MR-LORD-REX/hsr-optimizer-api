"""Exercise a locally running Uvicorn service with concurrent requests."""
import asyncio
import json
from pathlib import Path

import httpx

SRC = Path(__file__).resolve().parents[1]


async def main():
    payload = json.loads((SRC / "http/req/benchmark_default_enka.json").read_text(encoding="utf-8"))
    async with httpx.AsyncClient(base_url="http://127.0.0.1:8391", timeout=30) as client:
        endpoints = ["/health/ready", "/api/availableCharacters", "/api/availableSets", "/openapi.json"] * 4
        responses = await asyncio.gather(*(client.get(endpoint) for endpoint in endpoints))
        assert all(response.status_code in {200, 503} for response in responses)
        assert any(response.status_code == 200 for response in responses)
        for endpoint in endpoints[:4]:
            assert (await client.get(endpoint)).status_code == 200
        benchmarks = await asyncio.gather(*(client.post("/api/benchmark", json=payload["body"]) for _ in range(2)))
        assert all(response.status_code == 200 for response in benchmarks)
        results = [response.json() for response in benchmarks]
        assert results[0]["requestId"] != results[1]["requestId"]
        assert results[0]["comboDamage"] == results[1]["comboDamage"]
        expected = json.loads((SRC / "http/res/benchmark_default_enka.json").read_text(encoding="utf-8"))["body"]
        assert abs(results[0]["benchmark"]["scorePercent"] - expected["benchmark"]["scorePercent"]) < 1e-9
        report = {"clientDate": "2026-12-11", "uvicornWorkers": 2, "nodeWorkersPerUvicornProcess": 1,
            "concurrentCatalogAndHealthRequests": len(responses), "concurrentFullBenchmarks": len(results),
            "successfulBurstRequests": sum(response.status_code == 200 for response in responses),
            "boundedOverloadResponses": sum(response.status_code == 503 for response in responses),
            "allHttpStatuses": sorted(set(response.status_code for response in responses + benchmarks)),
            "independentRequestIds": True, "consistentResults": True,
            "scope": "Local Windows process scaling smoke; not a sustained load or deployment test."}
        (SRC / "runs/uvicorn-smoke.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(report, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
