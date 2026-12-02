"""Send a local fixture through the packaged API and verify expected text."""

from __future__ import annotations

import argparse
import base64
import os
from pathlib import Path

import httpx

from neuroroute.media import MAX_ATTACHMENT


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("modality", choices=("image", "audio"))
    parser.add_argument("file", type=Path)
    parser.add_argument("expected")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    with args.file.open("rb") as file:
        data = file.read(MAX_ATTACHMENT + 1)
    if len(data) > MAX_ATTACHMENT:
        parser.error("fixture exceeds the attachment limit")
    token = os.getenv("NEUROROUTE_API_TOKEN")
    headers = {"Authorization": f"Bearer {token}"} if token else None
    with httpx.Client(trust_env=False, timeout=35) as client:
        response = client.post(
            f"http://127.0.0.1:{args.port}/v1/inference",
            headers=headers,
            json={
                "text": "Read the attachment",
                "modality": args.modality,
                "attachment_base64": base64.b64encode(data).decode("ascii"),
                "budget": {"timeout_ms": 30000},
            },
        )
    response.raise_for_status()
    result = response.json()
    if (
        result["status"] != "accepted"
        or args.expected.casefold() not in result["answer"].casefold()
    ):
        raise SystemExit(f"Unexpected outcome: {result['status']} / {result['reason']}")
    print(result["answer"])


if __name__ == "__main__":
    main()
