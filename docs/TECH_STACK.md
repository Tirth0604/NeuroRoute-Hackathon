# Technology stack

Python 3.10+ and asyncio implement typed capability search, scoring, DAG execution and feedback. FastAPI, Pydantic and Uvicorn provide schema checking, OpenAPI and the same-origin API. SQLite stores execution summaries and observations. Optional loopback Ollama and llama.cpp servers supply local model inference. The small corpus uses standard-library sparse vectors, and the dashboard uses native browser APIs. Pytest, Coverage.py, Ruff and mypy provide validation. Docker Compose runs the single-process service, and GitHub Actions checks Python 3.10 and 3.12.
