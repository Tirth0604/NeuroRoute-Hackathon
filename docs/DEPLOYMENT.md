# Deployment

Run docker compose up --build for a single engine bound to localhost. Compose mounts a volume for SQLite and accepts NEUROROUTE_API_TOKEN from the environment. Before publishing access outside the host, set a long random token and use a TLS reverse proxy with rate limits. Use one API worker for consistent job polling and corpus updates. The default Compose service runs deterministic components. To enable Ollama or llama.cpp, run the API natively in the same loopback namespace as the model servers.

For native deployment install with python -m pip install . and run python -m uvicorn neuroroute.api:app. Configure NEUROROUTE_DB to point to a writable directory. Active jobs and document ingestion use process memory. Execution summaries and operational feedback survive restarts.
