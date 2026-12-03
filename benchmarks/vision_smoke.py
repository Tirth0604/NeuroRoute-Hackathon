"""Verify a configured local vision model with two generated PNG fixtures."""

import base64
import struct
import zlib
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from neuroroute.api import create_app


def png(rgb: tuple[int, int, int]) -> str:
    def chunk(kind: bytes, payload: bytes) -> bytes:
        return (
            struct.pack(">I", len(payload))
            + kind
            + payload
            + struct.pack(">I", zlib.crc32(kind + payload))
        )

    size = 128
    header = struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)
    pixels = (b"\0" + bytes(rgb) * size) * size
    data = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
    data += chunk(b"IDAT", zlib.compress(pixels)) + chunk(b"IEND", b"")
    return base64.b64encode(data).decode("ascii")


def main() -> None:
    with (
        TemporaryDirectory() as scratch,
        TestClient(create_app(Path(scratch) / "vision.sqlite", "")) as client,
    ):
        for color, rgb in (("red", (255, 0, 0)), ("blue", (0, 0, 255))):
            response = client.post(
                "/v1/inference",
                json={
                    "text": "What is the only color in this image? Answer with one word.",
                    "modality": "vision",
                    "attachment_base64": png(rgb),
                    "budget": {"timeout_ms": 30000},
                },
            )
            response.raise_for_status()
            result = response.json()
            print(
                color,
                result["status"],
                result["answer"],
                result["usage"]["elapsed_ms"],
                flush=True,
            )
            assert result["status"] == "accepted", result["trace"]
            assert result["answer"].strip().casefold().strip(".") == color
            assert result["graphs"][0]["nodes"][0]["id"] == "vision-model"


if __name__ == "__main__":
    main()
