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

Measured on 7 December on a laptop on mains power, with Qwen2.5 0.5B on the CPU and Qwen3 4B on a 4 GB GTX 1650. The full pipeline always runs the most expensive eligible graph. Costs use illustrative prices; the models are local and free to run.

| Benchmark | Full pipeline | Dynamic routing | Estimated cost |
| --- | ---: | ---: | ---: |
| 102-case reference suite | 95/102 | **96/102** | **−61%** |
| 255 natural-language requests (170 scored) | 148/170 | **165/170** | −21% |
| 50 GSM8K + 50 MMLU questions | 88/100 | 88/100 | 0% |

Dynamic routing wins where tools and quoted documents can answer. GSM8K and MMLU questions all go to the 4B model, so it costs the same as always using it.

Questions kept out of development (SciQ, MMLU, GSM8K, WebQuestions, everyday facts, tools and handbook):

| Questions | Original version | Previous version | Always 4B | NeuroRoute now | Cost against always 4B |
| --- | ---: | ---: | ---: | ---: | ---: |
| Set A: 170 open, 30 tools and handbook | 94/200 | 129/200 | 149/200 | **166/200** | −10% |
| Set B: 260 open | not run | 166/260 | 212/260 | 212/260 | −2.5% |
| Set C: 260 open, never used before | not run | not run | **181/260** | 180/260 | +0.5% |

Most of the gain on open questions comes from the stronger model, not from routing. Routing adds the exact tools and cited documents (17 more right on set A) and saves money on easy questions: on 40 everyday questions both were right every time and NeuroRoute cost 37% less. On hard short facts, trying the small model first costs slightly more. The 4B model is priced higher than the old 1.5B one, so the estimated cost per question rose 2.6 to 2.8 times. GSM8K word problems: 132 of 150 right. No wrong answer was marked as verified. [Method](docs/BENCHMARK_RESULTS.md#held-out-questions)

**Document answers.** Without models, on 602 SQuAD 2.0 questions the original code marked 227 of 316 unanswerable questions as verified. NeuroRoute marks 1. The price is coverage: only 8 of 284 answerable questions earn the verified label, against 162 before. With the models on, on 300 further questions, NeuroRoute refused 137 of 149 unanswerable ones, marked none of them as verified, and answered 73 of 151 answerable ones correctly.

![Accuracy against estimated cost for each routing policy](docs/natural-frontier.svg)

Latency per route on the 255 natural-language requests, with answers of up to 128 tokens:

| Request | Path chosen | Requests | Median latency | P95 latency | Mean model calls |
| --- | --- | ---: | ---: | ---: | ---: |
| Easy, exact | Calculator or catalog | 100 | under 16 ms | under 16 ms | 0 |
| Easy, open | 0.5B model, confident | 9 | 297 ms | 687 ms | 1 |
| Document question | Retrieval, quote and passage check | 35 | 234 ms | 265 ms | 0.89 |
| Easy but uncertain | 0.5B, then 4B | 44 | 1.1 s | 2.3 s | 2 |
| Complex | 4B model directly | 32 | 3.7 s | 3.7 s | 1 |
| Personal medical, legal or financial advice | Abstains before any model runs | 35 | under 16 ms | under 16 ms | 0 |

Word problems get up to 384 tokens and took 4.0 s on average.

**Answers can be wrong.** The models run offline, so they do not know recent news, and about 1 in 5 to 3 in 10 open test questions were scored wrong. [All benchmark results, methods and caveats](docs/BENCHMARK_RESULTS.md) · [Known limitations](docs/KNOWN_LIMITATIONS.md)

## Run it

On Windows, run `start-demo.cmd`. On other platforms, use Python 3.10 or newer:

~~~sh
python -m pip install -e .
python -m neuroroute --discover --open
~~~

Try **What's 15% of 240?**, **is relay faster than atlas?** and **Which tier handles interactive requests?**. These run on tools and retrieval without model weights. General questions need a local model server; see the [demo guide](docs/DEMO_GUIDE.md). With both models running, the **Easy**, **Unsure** and **Hard** buttons show a one-call answer, an escalation and a direct large-model answer.

## Project timeline

Work on NeuroRoute started on 29 November 2026, before the hackathon opened on 1 December. The first 19 commits in this repository show 3 December dates, but they were written on 29 November.

- **29 November, before the hackathon:** budget-aware inference graphs, the API and dashboard, neural retrieval, image and audio input, confidence calibration, cited-claim verification and the first 102-case benchmark.
- **3–6 December, during the hackathon:** provider budget enforcement, live model recovery, the inference workspace, learned routing without command prefixes, the full-pipeline baseline and cost tracking, token-confidence escalation, word-problem routing, the third model tier, the natural-language, GSM8K/MMLU and per-route benchmarks, and every result reported above. On 7 December, fixes for the 21 defects found by an audit, model health tracking, the live comparison panel, the Qwen2.5 and Qwen3 models, checked word problems, stricter document answers and the held-out evaluations.

## More

[Hackathon walkthrough](docs/HACKATHON_SUBMISSION.md) · [Architecture](docs/ARCHITECTURE.md) · [API](docs/API_SPECIFICATION.md) · [Deployment](docs/DEPLOYMENT.md) · [Known limitations](docs/KNOWN_LIMITATIONS.md) · [Decisions](docs/DECISION_LOG.md)

Development checks: `ruff check neuroroute tests benchmarks`, `mypy neuroroute`, `pytest -q`.
