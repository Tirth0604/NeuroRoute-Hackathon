# Deployment

Run docker compose up --build for a single engine bound to localhost. Compose mounts a volume for SQLite and accepts NEUROROUTE_API_TOKEN from the environment. Before publishing access outside the host, set a long random token and use a TLS reverse proxy with rate limits. Use one API worker for consistent job polling and corpus updates. The default Compose service runs deterministic components. To enable Ollama, llama.cpp or whisper.cpp, run the API natively in the same loopback namespace as the model servers. PNG OCR requires the Tesseract executable and English language data on the API host.

For native deployment install with python -m pip install . and run python -m uvicorn neuroroute.api:app. Configure NEUROROUTE_DB to point to a writable directory. Set NEUROROUTE_CORPUS_DIR to a folder of Markdown files to index them next to the demo handbook at startup. Active jobs and document ingestion use process memory. Execution summaries and operational feedback survive restarts.

Set `NEUROROUTE_LOG_FORMAT=json` before startup for structured application log messages. With Uvicorn, configure a handler with a message-only formatter when the collector requires each line to be raw JSON. Compose forwards the selected format.

For pre-generation input-token enforcement, use the validated llama.cpp b12835 server or a compatible build supporting `/v1/chat/completions/input_tokens` and streamed usage. Use a dedicated single-slot provider instance for the cancellation smoke test. [Provider API reference](https://github.com/ggml-org/llama.cpp/blob/b12835/tools/server/README.md)

Behind a proxy or on another hostname, either set an API token or list the hostname in `NEUROROUTE_ALLOWED_HOSTS`. `NEUROROUTE_RETENTION_DAYS` sets how long run metadata is kept.
