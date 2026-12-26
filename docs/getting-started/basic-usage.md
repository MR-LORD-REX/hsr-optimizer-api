# Basic usage

## Fetch and score a public build

Replace the example UID and character ID with a public showcase entry. The chosen character must wear six five-star +15 relics. Mixed sets are fine.

```python
import asyncio

from hoyo import Hoyo
from hsr_opt import Client


async def main() -> None:
    async with Hoyo.EnkaHSR() as enka:
        fetched = await enka.fetch_character(800556377, 1510)

    async with Client() as client:
        result = await client.benchmark(fetched)

    score = result.benchmark
    print(fetched.character.name, score.mode, score.eligibility)
    if score.scorePercent is None:
        print(score.unavailableReason)
    else:
        print(f"{score.scorePercent:.2f}% ({score.grade})")
    for piece in result.relicScores:
        print(piece.slot, piece.grade, piece.mainStatCorrect)


asyncio.run(main())
```

You can also run `python example.py` from the checkout. An Enka showcase can change. If the example character is missing, use `await enka.fetch_characters(uid)` to find a currently featured build.

## Use an owned HoYoLAB build

Pass the result of your authenticated hoyo-py call to the same method. The example takes an already configured owner client and passes the owner cookies only to hoyo-py.

```python
from hoyo import HSRClient
from hsr_opt import BenchmarkResponse, Client


async def score_owned(
    owner: HSRClient, uid: int, character_id: int, cookies: dict[str, str]
) -> BenchmarkResponse:
    fetched = await owner.fetch_character(uid, character_id, private_cookies=cookies)
    async with Client() as client:
        return await client.benchmark(fetched)
```

Enka and HoYoLAB can report different relic precision. Check `result.sourceProvider`, `result.valuePrecision` and `result.warnings` when comparing builds.

## Score several characters

Keep one optimizer client open to reuse connections and the version check. A detailed `Character` from a roster also works directly.

```python
from hoyo import Hoyo
from hsr_opt import Client


async def score_showcase(uid: int) -> None:
    async with Hoyo.EnkaHSR() as enka:
        roster = await enka.fetch_characters(uid)

    async with Client() as client:
        for build in roster.characters:
            if len(build.relics) != 6 or any(
                r.rarity != 5 or r.level != 15 for r in build.relics
            ):
                continue
            result = await client.benchmark(build)
            print(build.name, result.benchmark.grade)
```

The full response retains its language and schema version. A bare character only carries its provider, so the SDK supplies English and the default hoyo-py schema version. Compact profile summaries lack equipment and cannot be scored.

!!! info "What leaves your program"
    The optimizer receives the character build, source provider, language, schema version and selected benchmark options. The SDK replaces the envelope UID with `"redacted"`, sends an empty `player` object and omits extra profile fields. Fields attached directly to the character, including provider extras, are part of the build.

Continue to [custom teams and relic comparisons](../guides/advanced-usage.md) or the [result field guide](../reference/output-models.md).
