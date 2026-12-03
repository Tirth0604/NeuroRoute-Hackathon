"""Bounded PNG OCR and PCM WAV transcription components."""

from __future__ import annotations

import asyncio
import base64
import io
import json
import struct
import wave
from contextlib import suppress

from .components import Component, Facts, Output, Runner
from .local_http import post_json

MAX_ATTACHMENT = 512_000
MAX_ATTACHMENT_B64 = 4 * ((MAX_ATTACHMENT + 2) // 3)
PNG_HEADER = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"


def attachment_bytes(encoded: str) -> bytes:
    data = base64.b64decode(encoded, validate=True)
    if not data or len(data) > MAX_ATTACHMENT:
        raise ValueError("attachment_size")
    return data


def attachment_modality(data: bytes) -> str:
    if data.startswith(PNG_HEADER):
        return "image"
    if data[:4] == b"RIFF" and data[8:12] == b"WAVE":
        return "audio"
    raise ValueError("unsupported_attachment")


def decode_attachment(modality: str, encoded: str) -> bytes:
    return validate_attachment(modality, attachment_bytes(encoded))


def validate_attachment(modality: str, data: bytes) -> bytes:
    if modality in ("image", "vision"):
        if not data.startswith(PNG_HEADER) or len(data) < 33:
            raise ValueError("png_required")
        width, height = struct.unpack(">II", data[16:24])
        if not (
            0 < width <= 4096 and 0 < height <= 4096 and width * height <= 4_000_000
        ):
            raise ValueError("png_dimensions")
        return data
    if modality != "audio":
        raise ValueError("text_attachment_unsupported")
    try:
        with wave.open(io.BytesIO(data), "rb") as source:
            rate, frames = source.getframerate(), source.getnframes()
            if not (
                source.getnchannels() == 1
                and source.getsampwidth() == 2
                and rate == 16000
                and 0 < frames <= 15 * rate
                and len(source.readframes(frames)) == frames * 2
            ):
                raise ValueError("wav_format")
    except (wave.Error, EOFError) as exc:
        raise ValueError("wav_required") from exc
    return data


def ocr(command: str) -> Runner:
    async def image(
        facts: Facts, deps: tuple[Output, ...], tokens: int, timeout: float
    ) -> Output:
        process = await asyncio.create_subprocess_exec(
            command,
            "stdin",
            "stdout",
            "-l",
            "eng",
            "--psm",
            "6",
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
        try:
            rendered, _ = await process.communicate(facts.attachment)
        finally:
            if process.returncode is None:
                with suppress(ProcessLookupError):
                    process.kill()
                await process.wait()
        if process.returncode != 0:
            raise OSError("ocr_failed")
        return Output("image", rendered.decode("utf-8").strip()[:8000])

    return image


def transcribe(port: int) -> Runner:
    async def audio(
        facts: Facts, deps: tuple[Output, ...], tokens: int, timeout: float
    ) -> Output:
        response = await post_json(port, "/inference", timeout, wav=facts.attachment)
        text = response["text"]
        if not isinstance(text, str):
            raise TypeError("invalid_provider_response")
        return Output("audio", text.strip()[:8000])

    return audio


async def media_answer(
    facts: Facts, deps: tuple[Output, ...], tokens: int, timeout: float
) -> Output:
    text = deps[0].text
    if facts.structured and text:
        text = json.dumps({"answer": text})
    return Output("answer", text)


def media_components(
    command: str | None, whisper_port: int | None
) -> dict[str, Component]:
    readers = []
    if command is not None:
        readers.append(
            Component(
                "ocr-png",
                (),
                "image",
                ocr(command),
                0.8,
                250,
                3,
                "tool",
                8,
                ("image",),
            )
        )
    if whisper_port is not None:
        readers.append(
            Component(
                "transcribe-wav",
                (),
                "audio",
                transcribe(whisper_port),
                0.8,
                900,
                6,
                "model",
                25,
                ("audio",),
            )
        )
    components = list(readers)
    for reader in readers:
        components.append(
            Component(
                f"extract-{reader.output}",
                (reader.output,),
                "answer",
                media_answer,
                0.83,
                modalities=reader.modalities,
            )
        )
    return {component.id: component for component in components}
