"""Exercise inference and persistence under sustained local ASGI traffic."""

import argparse
import asyncio
import json
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from httpx import ASGITransport, AsyncClient

from neuroroute.api import MAX_ACTIVE, create_app


async def measure(
    seconds: float, concurrency: int, path: Path
) -> dict[str, int | float]:
    app = create_app(path, token="")
    started = time.monotonic()
    ids: set[str] = set()
    async with (
        app.router.lifespan_context(app),
        AsyncClient(
            transport=ASGITransport(app=app), base_url="http://localhost"
        ) as client,
    ):

        async def run(worker: int) -> None:
            while time.monotonic() - started < seconds:
                result = await client.post(
                    "/v1/inference", json={"text": f"Calculate: {worker} * 7"}
                )
                result.raise_for_status()
                body = result.json()
                assert body["status"] == "accepted" and body["answer"] == str(
                    worker * 7
                )
                identifier = body["id"]
                assert identifier not in ids
                ids.add(identifier)

        await asyncio.gather(*(run(worker) for worker in range(concurrency)))
        assert ids
        metrics = (await client.get("/v1/metrics")).json()
        assert metrics["sample"] == metrics["accepted"] == min(len(ids), 200)
    import sqlite3
    from contextlib import closing

    with closing(sqlite3.connect(path)) as database:
        assert database.execute("select count(*) from executions").fetchone()[0] == len(
            ids
        )
    return {
        "concurrency": concurrency,
        "completed": len(ids),
        "seconds": round(time.monotonic() - started, 2),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", type=float, default=60)
    parser.add_argument("--concurrency", type=int, default=4)
    args = parser.parse_args()
    if not 0 < args.seconds <= 600 or not 1 <= args.concurrency <= MAX_ACTIVE:
        parser.error(
            f"Duration must be within (0, 600] and concurrency within [1, {MAX_ACTIVE}]"
        )
    with TemporaryDirectory() as directory:
        print(
            json.dumps(
                asyncio.run(
                    measure(
                        args.seconds, args.concurrency, Path(directory) / "soak.sqlite"
                    )
                )
            )
        )


if __name__ == "__main__":
    main()
