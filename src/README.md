# Source and verification files

See the root [README](../README.md) for use cases, local setup, Docker and Render deployment.

- [models/](models): route request/response models; [api/](api): FastAPI, validation and worker management.
- [worker/](worker): headless Fribbels adapter and bundle build.
- [HTTP examples](http/index.json): actual sanitized requests and responses.
- [runs/](runs): independent provider/native controls and verification evidence.
- [Major game updates](game-updates.md), [producer findings](missing.md), and [renderer suggestions](../suggestions.md).

Use the project interpreter with `-B src/research/export_contract.py` to regenerate OpenAPI. Refresh samples with `generate_http_examples.py` after rebuilding the worker; `check_assets.py` checks their Fribbels icon URLs. Research reports retain native diagnostic fields, while card renderers consume the public response models.
