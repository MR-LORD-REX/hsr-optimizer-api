"""Deterministic separate process to exercise pipe, timeout, and shutdown behavior."""
import json
import sys
import time

for line in sys.stdin:
    frame = json.loads(line)
    operation = frame["operation"]
    if operation == "capabilities":
        result = {"engineRevision": "a" * 40, "dataVersion": "test"}
    elif operation == "slow":
        time.sleep(10)
        result = {"done": True}
    elif operation == "exit":
        sys.exit(1)
    elif operation == "invalid":
        print("not-json", flush=True)
        continue
    elif operation == "reject":
        print(json.dumps({"id": frame["id"], "ok": False, "error": {"code": "INVALID_BUILD", "message": "Invalid build.", "status": 422}}), flush=True)
        continue
    else:
        result = frame["payload"]
    print(json.dumps({"id": frame["id"], "ok": True, "result": result}), flush=True)
