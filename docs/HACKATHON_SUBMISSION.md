# NeuroRoute hackathon submission

**Category** — Adaptive AI inference and efficient orchestration

**Repository** — [NeuroRoute on GitHub](https://github.com/Tirth0604/NeuroRoute-Self-Optimizing-AI-Inference-)

## Project description

NeuroRoute builds an inference graph for each request under a time, token, and compute budget. It can answer directly with a calculator or catalog, retrieve and cite handbook evidence, invoke a local text or media model, and independently check whether a cited claim follows from its source. If a candidate fails verification, NeuroRoute can revise the graph, reuse completed work, and try another feasible path. When no feasible path remains, it abstains with a reason. The dashboard shows the selected graph, verification checks, timing, and resource use.

## Results

Every comparison below uses the same three local CPU models in ascending tiers: SmolLM2 135M, 360M and 1.7B. The baseline is the full pipeline, which always runs the most expensive eligible graph.

| Benchmark | Full pipeline | Dynamic routing | Cost change |
| --- | ---: | ---: | ---: |
| 102-case reference suite | 91/102, 42 model calls | **98/102, 21 model calls** | **−90%** |
| 255 natural-language requests (170 scored) | 149/170 | **169/170** | **−49%** |
| 50 GSM8K + 50 MMLU questions | **28/100** | 21/100 | −22% |

**How the cascade works.** An easy open question goes first to the 135M model. Its own token probabilities, read from the same call, give a confidence score at no extra cost. Above the profile threshold the answer is accepted after one call; below it the request escalates to the 360M model, and from there to the 1.7B model if it is still unsure. Multi-step and analytical requests go directly to the strongest model the deadline allows. [ADR 011](adr/ADR-011.md) The trace and dashboard show the confidence and the escalation. [ADR 010](adr/ADR-010.md)

**Learned routing.** Requests need no command prefixes. A learned analyzer predicts the task, complexity and advice sensitivity. On 255 unprefixed requests it chose the correct route for **254**, against **120** for the original keyword rules, and recognised all **35** personal advice requests, against **1** for the rules. [Natural-language results](BENCHMARK_RESULTS.md#natural-language-routing)

**Public questions, reported honestly.** On GSM8K and MMLU every policy scores low in absolute terms, and here dynamic routing is 22% cheaper but 7 answers less accurate than the full pipeline: on MMLU the 135M and 360M models were confidently wrong on 8 questions that the 1.7B model answered correctly. The first run there exposed two weaknesses: word problems were rated easy, and the old second-sample check cost more than it saved. Both were fixed and the questions rerun; no public question was used for training, and the change is disclosed with the results. [Public-dataset results](BENCHMARK_RESULTS.md#public-datasets-gsm8k-and-mmlu)

The repeated media and ambiguity evaluation scored **21/21** for each policy. This establishes that the tested workflows worked with the recorded providers. Sensitive requests abstain. The independent verifier covers claims against supplied evidence, with a separately measured false-acceptance and coverage tradeoff. [Benchmark methods and results](BENCHMARK_RESULTS.md) · [Failure-injection runner](../benchmarks/replanning.py)

On five separate failure and control fixtures repeated three times, full dynamic routing scored **15/15**, versus **9/15** for dynamic routing with verification and a single attempt, and **6/15** for static routing. Revisions recovered the contradictory draft and unavailable provider in every round. Both dynamic variants chose the wider retrieval path on the weak-retrieval case. The unrecoverable control abstained. Component failures are injected, so this result measures recovery behavior and cannot establish real-provider latency or failure frequency.

The opt-in cited-claim verifier uses a **0.85** support threshold selected on in-domain validation examples. It accepted 9 of 16 supported claims and zero of 32 unsupported claims on the held-out in-domain examples. The threshold search on the adversarial ANLI sample did not find an eligible threshold with useful coverage. That result limits broader verifier deployment. [Threshold selection and held-out results](BENCHMARK_RESULTS.md#verifier-threshold-selection)

## Three-minute judge walkthrough

Start in **Inference workspace** with both settings on automatic. Run **Math** to see a calculator-only graph, **Easy: small model** to see the 135M model answer confidently in one call, **Unsure: escalates** to see a low token-confidence answer hand off to the 360M model, **Hard: large model** to see a complex request go straight to the 360M model. Inspect the task, complexity, effective profile and model name above the answer. For retrieval, **Index document text** and run the prefilled cited question. For a PNG or WAV, leave modality detection on automatic or select an explicit media mode. Media providers require separate setup.

For the model centerpiece, select **Watch recorded retry**. For a live run, start the local providers, then open **Run your own comparison**, select **Load a live example**, and select **Compare retries off and on**. The same SmolLM2 draft fails the quote check in both arms. With retries off NeuroRoute abstains. With retries on it reuses the retrieved source and returns a cited handbook answer with zero extra model calls. The side-by-side cards show the first graph, verification check, revised graph, final answer, timing and model calls. [Start the two local models and reproduce the rehearsal](DEMO_GUIDE.md#live-model-recovery)

In the separate paired real-model benchmark, enabling revisions recovered six answers across 36 matched trials, raising the score from **27/36 to 33/36** at the same **30 model calls**. One wrong-topic quotation persisted in both arms. [Paired benchmark](BENCHMARK_RESULTS.md#paired-real-model-recovery)

After enforcing explicitly named sources, repeating the same benchmark scored **36/36 versus 27/36** with revisions enabled, at the same **30 model calls** per arm and a **188 ms** increase in observed p95. The previous wrong-topic case now recovers through a cited extract. [Named-source recheck](BENCHMARK_RESULTS.md#named-source-recheck)

From the repository root, install and launch the application. The core demo works without model weights.

```powershell
python -m pip install -e .
python -m uvicorn neuroroute.api:app --host 127.0.0.1 --port 8000
```

Open the [dashboard](http://127.0.0.1:8000/). Keep the graph and result panel visible.

| Show | Enter | Point out |
| --- | --- | --- |
| Fast path | `Calculate: 6 * (4 + 3)` | The tool returns 42 with zero model calls. |
| Retrieval | `Docs: which tier handles interactive requests?` | The response cites `routing#1` and the graph shows retrieval and extraction. |
| Parallel graph | `Compare latency: relay, atlas` | Two independent lookups feed a comparison. Relay is lower by 44 ms. |
| Budget stop | Repeat the comparison with the tool budget set to 1 | The planner abstains before executing either lookup. |

In a second terminal, run the controlled escalation demo. It uses the production planner and verifier with injected failures, so the judge can reproduce the same failure without relying on a model to generate a bad answer.

```powershell
python -m benchmarks.replanning --repeats 3
```

Show the contradictory-draft row and the replacement graph, then show the unrecoverable control. Close with the CPU comparison in the Results section. For a fully configured local model, image, or audio demo, follow the [provider walkthrough](DEMO_GUIDE.md).

## Requirement checklist

| Deliverable | Evidence |
| --- | --- |
| Input and complexity estimation | Learned task, complexity and sensitivity analysis with no command prefixes, plus explicit commands as a fast path |
| At least three executable components | Calculator, catalog, retrieval, local text generation, OCR, vision, and transcription |
| Dynamic routing | Typed graph generation, budget-aware candidate ranking, parallel lookup, and trace rationale |
| Confidence estimation | Structural and evidence checks, scoped calibration, and opt-in independent entailment |
| Cost and latency tracking | Per-node timing, elapsed time, model and tool calls, tokens, compute units, and estimated cost from per-token prices |
| Automatic escalation and stop | Model or retrieval changes, authorized tool proposals, deadline and budget limits, and abstention |
| Measured improvement | Full-pipeline, fixed-model and static baselines, a natural-language set, repeated CPU runs, and verification and revision ablations |

The standard configuration runs locally and records zero API fees. Hardware and electricity costs are outside these results. The supported document path retrieves indexed text and can fall back to a cited excerpt. The media and cited-claim workflows depend on installed providers. General model answers remain heuristic. Sensitive requests may abstain, and verified financial advice is outside the demonstrated scope.

[API contract](API_SPECIFICATION.md) · [Final phase audit](FINAL_AUDIT.md) · [Known limitations](KNOWN_LIMITATIONS.md)
