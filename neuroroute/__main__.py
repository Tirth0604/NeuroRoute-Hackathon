"""Start the local NeuroRoute workspace from one command."""

from __future__ import annotations

import argparse
import os
import shutil
import threading
import time
import webbrowser

import uvicorn

from .llama import installed_llama_models
from .local_http import discover_json


def discover_demo_providers() -> None:
    """Use the documented loopback demo ports if the operator left them unset."""
    for key, ports in (
        ("NEUROROUTE_LLAMA_PORTS", (11435, 11436, 11440)),
        ("NEUROROUTE_VISION_PORT", (11439,)),
    ):
        if key not in os.environ:
            matches = installed_llama_models(ports)
            if matches:
                os.environ[key] = ",".join(str(port) for port, _ in matches)
    if "NEUROROUTE_WHISPER_PORT" not in os.environ:
        try:
            if discover_json(11438, "/health").get("status") == "ok":
                os.environ["NEUROROUTE_WHISPER_PORT"] = "11438"
        except (OSError, TypeError, ValueError):
            pass
    if "NEUROROUTE_OCR_COMMAND" not in os.environ and shutil.which("tesseract"):
        os.environ["NEUROROUTE_OCR_COMMAND"] = "tesseract"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument(
        "--discover", action="store_true", help="check standard local provider ports"
    )
    parser.add_argument(
        "--open", action="store_true", help="open the dashboard after startup"
    )
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535:
        parser.error("--port must be between 1024 and 65535")
    if args.discover:
        discover_demo_providers()

    url = f"http://127.0.0.1:{args.port}/"
    server = uvicorn.Server(
        uvicorn.Config("neuroroute.api:app", host="127.0.0.1", port=args.port)
    )
    print(
        f"NeuroRoute workspace: {url}\nPress Ctrl+C to stop the local service.",
        flush=True,
    )

    def show_dashboard() -> None:
        until = time.monotonic() + 25
        while (
            not server.started and not server.should_exit and time.monotonic() < until
        ):
            time.sleep(0.1)
        if server.started:
            webbrowser.open(url)

    if args.open:
        threading.Thread(target=show_dashboard, daemon=True).start()
    server.run()


if __name__ == "__main__":
    main()
