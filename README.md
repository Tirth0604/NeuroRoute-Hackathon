# NeuroRoute

A fixed pipeline spends the same compute on "what is 6 × 7" as on "design a rate limiter". NeuroRoute builds a request-specific inference graph instead. It estimates the task and complexity, chooses tools, retrieval and local models under a time, token and cost budget, checks the answer, and then accepts it, revises the graph or abstains.

~~~mermaid
flowchart LR
    Input --> Analyze["Analyze: learned task, complexity, sensitivity"] --> Plan["Plan: budget-aware graph"] --> Execute --> Verify
    Verify -->|Revise| Plan
    Verify -->|Accept or abstain| Result
    Execute --> Trace --> History --> Plan
~~~

## Results

Measured on a laptop CPU with two small local models (SmolLM2 135M and 360M), comparing dynamic routing with a fixed pipeline that always runs the most expensive eligible graph:

| Benchmark | Full pipeline | Dynamic routing | Cost |
| --- | ---: | ---: | ---: |
| 102-case reference suite | 94/102 | **98/102** | **−78%** |
| 255 natural-language requests (170 scored) | 154/170 | **169/170** | **−40%** |
| 50 GSM8K + 50 MMLU questions | 17/100 | **18/100** | **−11%** |

A small model answers first when the request is easy. If its own token probabilities show it is unsure, the request escalates to the larger model; complex requests go to the larger model directly. Requests need no command prefixes: a learned analyzer picks the route for 254 of 255 natural-language requests, against 120 for the original keyword rules.

![Accuracy against estimated cost for each routing policy](docs/natural-frontier.svg)

Each request gets the cheapest path that can answer it. Measured per route on the same 255 requests, with full-length answers:

| Request | Path chosen | Requests | Median latency | P95 latency | Model calls |
| --- | --- | ---: | ---: | ---: | ---: |
| Easy, exact | Calculator or catalog | 99 | 0.3 ms | 0.6 ms | 0 |
| Easy, open | Small model, confident | 16 | 157 ms | 1.1 s | 1 |
| Document question | Retrieval and cited extract | 35 | 0.4 ms | 0.5 ms | 0 |
| Easy but uncertain | Small model, then escalated to large | 39 | 1.5 s | 4.7 s | 2 |
| Complex | Large model directly | 30 | 2.4 s | 3.8 s | 1 |
| Personal medical, legal or financial advice | Abstains before any model runs | 36 | 0.1 ms | 0.3 ms | 0 |

[All benchmark results, methods and caveats](docs/BENCHMARK_RESULTS.md) · [Known limitations](docs/KNOWN_LIMITATIONS.md)

## Run it

On Windows, run `start-demo.cmd`. On other platforms, use Python 3.10 or newer:

~~~sh
python -m pip install -e .
python -m neuroroute --discover --open
~~~

Try **What's 15% of 240?**, **is relay faster than atlas?** and **Which tier handles interactive requests?**. These run on tools and retrieval without model weights. General questions need a local model server; see the [demo guide](docs/DEMO_GUIDE.md). With the two models running, the **Easy**, **Unsure** and **Hard** buttons show a one-call answer, an escalation and a direct large-model answer.

## Project timeline

Work on NeuroRoute started on 29 November 2026, before the hackathon opened on 1 December. The first 19 commits in this repository show 3 December dates, but they were written on 29 November.

- **29 November, before the hackathon:** budget-aware inference graphs, the API and dashboard, neural retrieval, image and audio input, confidence calibration, cited-claim verification and the first 102-case benchmark.
- **3–6 December, during the hackathon:** provider budget enforcement, live model recovery, the inference workspace, learned routing without command prefixes, the full-pipeline baseline and cost tracking, token-confidence escalation, word-problem routing, the natural-language, GSM8K/MMLU and per-route benchmarks, and every result reported above.

## More

[Hackathon walkthrough](docs/HACKATHON_SUBMISSION.md) · [Architecture](docs/ARCHITECTURE.md) · [API](docs/API_SPECIFICATION.md) · [Deployment](docs/DEPLOYMENT.md) · [Known limitations](docs/KNOWN_LIMITATIONS.md) · [Decisions](docs/DECISION_LOG.md)

Development checks: `ruff check neuroroute tests benchmarks`, `mypy neuroroute`, `pytest -q`.
