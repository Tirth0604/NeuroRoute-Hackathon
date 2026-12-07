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

Measured on 7 December on a laptop CPU on mains power, with three local models (SmolLM2 135M, Qwen2.5 0.5B and Qwen2.5 1.5B). The full pipeline always runs the most expensive eligible graph.

| Benchmark | Full pipeline | Dynamic routing | Estimated cost |
| --- | ---: | ---: | ---: |
| 102-case reference suite | 82/102 | **96/102** | **−59%** |
| 255 natural-language requests (170 scored) | 135/170 | **168/170** | −15% |
| 50 GSM8K + 50 MMLU questions | 59/100 | 59/100 | 0% |

Dynamic routing wins where tools and quoted documents can answer. Where every answer needs a model, as on GSM8K and MMLU, it sends the question to the 1.5B model and costs the same as always using it.

200 questions kept out of development (SciQ, MMLU, GSM8K, tools and handbook):

| Policy | Correct | Open questions (170) | Model calls | Estimated cost | Wrong answers marked as verified |
| --- | ---: | ---: | ---: | ---: | ---: |
| Original code, SmolLM2 models | 94/200 | 65 | 298 | $0.0358 | 34 of 90 |
| Previous version, SmolLM2 models | 96/200 | 68 | 213 | $0.0366 | 0 of 28 |
| Always Qwen2.5 1.5B | 109/200 | **100** | 200 | $0.0423 | none marked |
| **NeuroRoute now** | **129/200** | 99 | 195 | $0.0406 | **0 of 24** |

Most of the gain on open questions comes from the stronger models, not from routing. On a second set of 260 new open questions NeuroRoute and always using the 1.5B model both scored 166, with NeuroRoute 1.5% cheaper. On the 40 everyday questions in that set both were right every time and NeuroRoute was 24% cheaper. [Method](docs/BENCHMARK_RESULTS.md#held-out-questions)

**Document answers.** On 602 SQuAD 2.0 questions over 65 passages, first used after the rule was frozen, the original code marked 227 of 316 unanswerable questions as verified. NeuroRoute now marks 1. The price is coverage: 8 of 284 answerable questions earn the verified label, against 162 correctly labelled before. The rest are shown as unverified quotes or abstained. This run used no model. With the models on, NeuroRoute refused 148 of 158 unanswerable questions in the first half of that set.

![Accuracy against estimated cost for each routing policy](docs/natural-frontier.svg)

Latency per route on the 255 natural-language requests, with answers of up to 128 tokens:

| Request | Path chosen | Requests | Median latency | P95 latency | Mean model calls |
| --- | --- | ---: | ---: | ---: | ---: |
| Easy, exact | Calculator or catalog | 100 | under 16 ms | under 16 ms | 0 |
| Easy, open | 0.5B model, confident | 12 | 321 ms | 719 ms | 1 |
| Document question | Retrieval, quote and passage check | 35 | 203 ms | 297 ms | 0.89 |
| Easy but uncertain | 0.5B, then 1.5B | 41 | 1.2 s | 2.8 s | 2 |
| Complex | 1.5B model directly | 32 | 3.4 s | 6.6 s | 1 |
| Personal medical, legal or financial advice | Abstains before any model runs | 35 | under 16 ms | under 16 ms | 0 |

Word problems get up to 384 tokens and took 7.6 s on average.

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
- **3–6 December, during the hackathon:** provider budget enforcement, live model recovery, the inference workspace, learned routing without command prefixes, the full-pipeline baseline and cost tracking, token-confidence escalation, word-problem routing, the third model tier, the natural-language, GSM8K/MMLU and per-route benchmarks, and every result reported above. On 7 December, fixes for the 21 defects found by an audit, model health tracking, the live comparison panel, the Qwen2.5 models, checked word problems, stricter document answers and the held-out evaluations.

## More

[Hackathon walkthrough](docs/HACKATHON_SUBMISSION.md) · [Architecture](docs/ARCHITECTURE.md) · [API](docs/API_SPECIFICATION.md) · [Deployment](docs/DEPLOYMENT.md) · [Known limitations](docs/KNOWN_LIMITATIONS.md) · [Decisions](docs/DECISION_LOG.md)

Development checks: `ruff check neuroroute tests benchmarks`, `mypy neuroroute`, `pytest -q`.
