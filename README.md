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

Measured on a laptop CPU with three local models in ascending tiers (SmolLM2 135M, 360M and 1.7B), comparing dynamic routing with a fixed pipeline that always runs the most expensive eligible graph:

| Benchmark | Full pipeline | Dynamic routing | Cost |
| --- | ---: | ---: | ---: |
| 102-case reference suite | 91/102 | **98/102** | **−90%** |
| 255 natural-language requests (170 scored) | 149/170 | **169/170** | **−49%** |
| 50 GSM8K + 50 MMLU questions | **28/100** | 21/100 | −22% |

A small model answers first when the request is easy. If its own token probabilities show it is unsure, the request climbs to the 360M model and then the 1.7B model; complex requests go to the 1.7B model directly. On the public questions dynamic routing is cheaper but less accurate: on MMLU the small model was confidently wrong often enough to cost 7 answers. [Why](docs/BENCHMARK_RESULTS.md#public-datasets-gsm8k-and-mmlu) Requests need no command prefixes: a learned analyzer picks the route for 254 of 255 natural-language requests, against 120 for the original keyword rules.

![Accuracy against estimated cost for each routing policy](docs/natural-frontier.svg)

Each request gets the cheapest path that can answer it. Measured per route on the same 255 requests, with answers of up to 128 tokens and a 24 s deadline:

| Request | Path chosen | Requests | Median latency | P95 latency | Mean model calls |
| --- | --- | ---: | ---: | ---: | ---: |
| Easy, exact | Calculator or catalog | 99 | 0.4 ms | 0.8 ms | 0 |
| Easy, open | 135M model, confident | 17 | 215 ms | 2.0 s | 1 |
| Document question | Retrieval and cited extract | 35 | 0.6 ms | 1.1 ms | 0 |
| Easy but uncertain | 135M, then 360M, then 1.7B while unsure | 38 | 2.5 s | 24 s | 2.66 |
| Complex | 1.7B model directly | 30 | 11.8 s | 24 s | 1 |
| Personal medical, legal or financial advice | Abstains before any model runs | 36 | 1.8 ms | 4.4 ms | 0 |

The 1.7B model generates about ten tokens a second on four CPU threads, so a full 128-token answer takes around 12 s, well above the brief's 2.5 s example; 11 of the 68 requests that reached it hit the 24 s deadline and abstained. With 24-token answers on the 102-case suite, dynamic routing's p95 latency was 0.7 s.

[All benchmark results, methods and caveats](docs/BENCHMARK_RESULTS.md) · [Known limitations](docs/KNOWN_LIMITATIONS.md)

## Run it

On Windows, run `start-demo.cmd`. On other platforms, use Python 3.10 or newer:

~~~sh
python -m pip install -e .
python -m neuroroute --discover --open
~~~

Try **What's 15% of 240?**, **is relay faster than atlas?** and **Which tier handles interactive requests?**. These run on tools and retrieval without model weights. General questions need a local model server; see the [demo guide](docs/DEMO_GUIDE.md). With the three models running, the **Easy**, **Unsure** and **Hard** buttons show a one-call answer, an escalation and a direct large-model answer.

## Project timeline

Work on NeuroRoute started on 29 November 2026, before the hackathon opened on 1 December. The first 19 commits in this repository show 3 December dates, but they were written on 29 November.

- **29 November, before the hackathon:** budget-aware inference graphs, the API and dashboard, neural retrieval, image and audio input, confidence calibration, cited-claim verification and the first 102-case benchmark.
- **3–6 December, during the hackathon:** provider budget enforcement, live model recovery, the inference workspace, learned routing without command prefixes, the full-pipeline baseline and cost tracking, token-confidence escalation, word-problem routing, the third model tier, the natural-language, GSM8K/MMLU and per-route benchmarks, and every result reported above.

## More

[Hackathon walkthrough](docs/HACKATHON_SUBMISSION.md) · [Architecture](docs/ARCHITECTURE.md) · [API](docs/API_SPECIFICATION.md) · [Deployment](docs/DEPLOYMENT.md) · [Known limitations](docs/KNOWN_LIMITATIONS.md) · [Decisions](docs/DECISION_LOG.md)

Development checks: `ruff check neuroroute tests benchmarks`, `mypy neuroroute`, `pytest -q`.
