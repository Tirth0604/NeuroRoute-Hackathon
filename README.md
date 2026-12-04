# NeuroRoute

[Hackathon submission and judge walkthrough](docs/HACKATHON_SUBMISSION.md)

## Start here

On Windows, open this folder and run `start-demo.cmd` (or double-click it). It creates a project-local environment on first run, installs the required packages if needed, and opens the dashboard. First-time installation needs access to the Python package index.

Choose **Try 2 + 2** to see a question answered by a calculator, or **Watch recorded retry** to see a real model answer rejected and replaced by a cited answer. Both work without downloading model weights. **Which examples can I run?** shows optional tools that are available. On other platforms, install with `python -m pip install -e .` and run `python -m neuroroute --discover --open`.

NeuroRoute builds and executes a request-specific inference graph under a latency and compute budget. It can use a calculator, look up a structured record, retrieve handbook evidence, or run a local language model. The verifier can accept a response, select a different feasible graph, or abstain. The dashboard exposes the decisions, node timing and resource use for each request. Optional local providers add semantic retrieval, image text recognition and WAV transcription.

~~~mermaid
flowchart LR
    Input --> Analyze --> Plan --> Execute --> Verify
    Components --> Plan
    Execute --> Trace
    Verify -->|Revise| Plan
    Verify -->|Accept or abstain| Result
    Trace --> History --> Plan
~~~

## Run locally

Use Python 3.10 or newer.

~~~sh
python -m pip install -e ".[dev]"
python -m uvicorn neuroroute.api:app
~~~

Open [the dashboard](http://127.0.0.1:8000) or [the API reference](http://127.0.0.1:8000/docs). Try **Calculate: 6 * (4 + 3)**, **Lookup: relay**, and **Docs: which tier handles interactive requests?**. Set compute units to 1 to see controlled abstention.

~~~sh
curl -H "Content-Type: application/json" -d '{"text":"Calculate: 6 * (4 + 3)"}' http://127.0.0.1:8000/v1/inference
~~~

No network or model weights are needed for the deterministic routes. General text generation requires local model servers. Configure NEUROROUTE_LLAMA_PORTS or NEUROROUTE_OLLAMA_MODELS before starting the API. The demo guide covers the additional provider settings and sample files. Use an API token and an access-controlled TLS proxy for nonlocal deployment. [Deployment](docs/DEPLOYMENT.md) · [API contract](docs/API_SPECIFICATION.md)

## Validate and demonstrate

~~~sh
ruff format --check neuroroute tests benchmarks
ruff check neuroroute tests benchmarks
mypy neuroroute
coverage run --source=neuroroute -m pytest -q
coverage report -m
~~~

Follow the [demo guide](docs/DEMO_GUIDE.md) to run real CPU inference. The [evaluation protocol](docs/EVALUATION_FRAMEWORK.md) describes reference scoring, fixed-model baselines and ablations. [Benchmark results](docs/BENCHMARK_RESULTS.md) records measured outcomes and limitations.

[Architecture](docs/ARCHITECTURE.md) · [Implementation progress](docs/PROGRESS.md) · [Known limitations](docs/KNOWN_LIMITATIONS.md)

See the [requirement-by-requirement audit](docs/REQUIREMENTS_AUDIT.md) for implementation evidence and open items.
