"""Run after installing the SDK with python -m pip install -e ."""

import asyncio

from hoyo import Hoyo
from hsr_opt import Client



async def main() -> None:
    # Use a public showcase UID and an equipped character from that showcase.
    async with Hoyo.EnkaHSR() as enka:
        character = await enka.fetch_character(800556377, 1510)

    async with Client() as client:
        result = await client.benchmark(character)

    score = result.benchmark
    if score.scorePercent is None:
        print(score.unavailableReason)
    else:
        print(f"{character.character.name}: {score.scorePercent:.2f}% ({score.grade})")
    for relic in result.relicScores:
        print(relic.slot, relic.grade, relic.scorePercent)


if __name__ == "__main__":
    asyncio.run(main())
