# HSR Optimizer SDK

Pass a [hoyo-py](https://mr-lord-rex.github.io/hoyo-py/) character to the Fribbels benchmark API and get a typed result with a score, combat stats, and six relic grades. The SDK works with both public Enka builds and owned HoYoLAB builds.

[Install the SDK](getting-started/installation.md){ .md-button .md-button--primary }
[Run a benchmark](getting-started/basic-usage.md){ .md-button }

## Already have a character?

```python
from hsr_opt import BenchmarkResponse, CharacterInput, Client



async def score_build(character: CharacterInput) -> BenchmarkResponse:
    async with Client() as client:
        return await client.benchmark(character)
```

Use the return value of `await fetch_character(...)` or a detailed character from a roster. The SDK gets server capabilities, compares the hoyo-py versions and submits the build. The hosted [HSR Optimizer API](https://hsr-optimizer-api.onrender.com/docs) runs Fribbels.

## Choose a task

| I want to… | Start here |
| --- | --- |
| Fetch an Enka or HoYoLAB build | [Basic usage](getting-started/basic-usage.md) |
| Change teammates, compare relics or test an eidolon | [Advanced usage](guides/advanced-usage.md) |
| Use my own server and API key | [Client settings](getting-started/installation.md#use-your-own-host) |
| Inspect the JSON sent to each endpoint | [Methods and API paths](reference/methods.md) and [request models](reference/request-models.md) |
| Show a score, relic grades, or stat changes | [Output models](reference/output-models.md) |
| Understand a warning or a rejected character | [Versions and errors](guides/versions-and-errors.md) |

!!! note "What the benchmark measures"
    The current adapter needs all six equipped relics at five stars and +15. Fribbels normalizes character and light cone levels to 80, maximizes traces, and uses preset teammate buffs. The result describes the chosen rotation and settings. Review `result.assumptions` and `result.warnings` before displaying comparisons.
