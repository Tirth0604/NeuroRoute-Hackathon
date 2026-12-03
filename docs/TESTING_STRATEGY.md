# Testing strategy

| Check | Evidence |
| --- | --- |
| Scheduling and validity | Engine tests cover cycles, broken dependencies, invalid outputs and parallel branches. |
| Failure and termination | Provider and engine tests cover disconnect, timeouts, unavailable providers, fallback, revision exhaustion, retrieval failure, tool errors, cancellation and budget limits. |
| API and durability | API tests cover authentication, typed responses, capacity, graph inspection and SQLite redaction. The HTTP soak checks repeated writes and outputs. |
| Real providers | See [demo commands](DEMO_GUIDE.md) for llama.cpp, OCR, speech recognition, vision, embeddings and NLI. |
| Quality and dependency checks | CI runs Ruff, mypy, tests, coverage and the Python advisory audit. |

The direct runtime requirements are accounted for by the API (FastAPI, Pydantic and HTTPX), ASGI deployment (Uvicorn), and the NLI adapter (ONNX Runtime, tokenizers and NumPy). Pytest, Ruff, mypy and Coverage.py are development checks. Lint checks unused imports. Code review checks repeated provider paths, unused components and unnecessary dependencies.
Test graph contract and cycle validation, resource rejection, dependency scheduling, cancellation and timeouts. Exercise calculator, corpus, fallback, replanning and abstention through normal entry points. Use a clearly labeled deterministic transport for failure injection and a separately run Ollama smoke test. Run format, lint, type and coverage gates where available.
