# NeuroRoute hackathon submission

**Category** — Adaptive AI inference and efficient orchestration

**Repository** — [NeuroRoute on GitHub](https://github.com/Tirth0604/NeuroRoute-Hackathon)

## Project description

NeuroRoute builds an inference graph for each request under a time, token, and compute budget. It can answer directly with a calculator or catalog, retrieve and cite handbook evidence, invoke a local text or media model, and independently check whether a cited claim follows from its source. If a candidate fails verification, NeuroRoute can revise the graph, reuse completed work, and try another feasible path. When no feasible path remains, it abstains with a reason. The dashboard shows the selected graph, verification checks, timing, and resource use.

## Results

Every comparison uses the same two local models: Qwen2.5 0.5B on the CPU and Qwen3 4B on a 4 GB laptop GPU. The baseline is the full pipeline, which always runs the most expensive eligible graph.

| Benchmark | Full pipeline | Dynamic routing | Estimated cost |
| --- | ---: | ---: | ---: |
| 102-case reference suite | 95/102 | **96/102** | **−61%** |
| 255 natural-language requests (170 scored) | 148/170 | **165/170** | −21% |
| 50 GSM8K + 50 MMLU questions | 88/100 | 88/100 | 0% |

Held-out questions:

| Questions | Original version | Previous version | Always 4B | NeuroRoute now | Cost against always 4B |
| --- | ---: | ---: | ---: | ---: | ---: |
| Set A: 170 open, 30 tools and handbook | 94/200 | 129/200 | 149/200 | **166/200** | −10% |
| Set B: 260 open | not run | 166/260 | 212/260 | 212/260 | −2.5% |
| Set C: 260 open, never used before | not run | not run | **181/260** | 180/260 | +0.5% |

Most of the gain on open questions comes from the stronger model, not from routing. Routing adds the exact tools and cited documents (17 more right on set A) and saves money on easy questions: on 40 everyday questions both were right every time and NeuroRoute cost 37% less. On hard short facts, trying the small model first costs slightly more. The 4B model is priced higher than the old 1.5B one, so the estimated cost per question rose 2.6 to 2.8 times. [Held-out results](BENCHMARK_RESULTS.md#held-out-questions)

**How the cascade works.** A learned router predicts whether the 0.5B model will be sure enough on a short open question. If not, it goes straight to the 4B model ([ADR 015](adr/ADR-015.md)). Otherwise the 0.5B model starts. Its token probabilities, read from the same call, give a confidence score at no extra cost. Above the profile threshold the answer is accepted after one call; below it the 4B model is asked. Longer, multi-step and multiple-choice requests go directly to the strongest model the deadline allows. Model answers are always labelled unverified. [ADR 013](adr/ADR-013.md) · [ADR 014](adr/ADR-014.md)

**Word problems.** The model writes its steps and the calculator rechecks every one. In the quality profile a second model solves the problem again, and the dashboard shows whether the two agree. On held-out GSM8K, 132 of 150 were right.

**Document answers.** On 602 SQuAD 2.0 questions over 65 passages, first used after the rule was frozen, the original code marked 227 of 316 unanswerable questions as verified. NeuroRoute now marks 1. The price is coverage: 8 of 284 answerable questions earn the verified label, against 162 correctly labelled before. The rest are shown as unverified quotes or abstained. This run used no model. With the models on, on 300 further questions, NeuroRoute refused 137 of 149 unanswerable ones, marked none of them as verified, and answered 73 of 151 answerable ones correctly.

**Learned routing.** Requests need no command prefixes. On the project's 255 unprefixed requests the learned analyzer chose the correct route for all 255, against 120 for the original keyword rules, and caught all 35 personal advice requests, against 1. On 275 requests written after the analyzer was frozen it routed 267 correctly. [Natural-language results](BENCHMARK_RESULTS.md#natural-language-routing)

The repeated media and ambiguity evaluation scored **21/21** for each policy. This establishes that the tested workflows worked with the recorded providers. Sensitive requests abstain. The independent verifier covers claims against supplied evidence, with a separately measured false-acceptance and coverage tradeoff. [Benchmark methods and results](BENCHMARK_RESULTS.md) · [Failure-injection runner](../benchmarks/replanning.py)

On five separate failure and control fixtures repeated three times, full dynamic routing scored **15/15**, versus **9/15** for dynamic routing with verification and a single attempt, and **6/15** for static routing. Revisions recovered the contradictory draft and unavailable provider in every round. Both dynamic variants chose the wider retrieval path on the weak-retrieval case. The unrecoverable control abstained. Component failures are injected, so this result measures recovery behavior and cannot establish real-provider latency or failure frequency.

The opt-in cited-claim verifier uses a **0.85** support threshold selected on in-domain validation examples. It accepted 9 of 16 supported claims and zero of 32 unsupported claims on the held-out in-domain examples. The threshold search on the adversarial ANLI sample did not find an eligible threshold with useful coverage. That result limits broader verifier deployment. [Threshold selection and held-out results](BENCHMARK_RESULTS.md#verifier-threshold-selection)

## Three-minute judge walkthrough

Start in **Inference workspace** with both settings on automatic. Run **Math** to see a calculator-only graph, **Easy: small model** to see the 0.5B model answer confidently in one call, **Unsure: escalates** to see a low token-confidence answer hand off to the 4B model, **Hard: large model** to see a complex request go straight to the 4B model, and **Word problem** to see each step rechecked. **Run both** compares any question with a fixed pipeline. Inspect the task, complexity, effective profile and model name above the answer. For retrieval, **Index document text** and run the prefilled cited question. For a PNG or WAV, leave modality detection on automatic or select an explicit media mode. Media providers require separate setup.

For the model centerpiece, select **Watch recorded retry**. For a live run, start the local providers, then open **Run your own comparison**, select **Load a live example**, and select **Compare retries off and on**. The same SmolLM2 draft fails the quote check in both arms. With retries off NeuroRoute abstains. With retries on it reuses the retrieved source and returns a cited handbook answer with zero extra model calls. The side-by-side cards show the first graph, verification check, revised graph, final answer, timing and model calls. [Start the two local models and reproduce the rehearsal](DEMO_GUIDE.md#live-model-recovery)

In the paired real-model benchmark with Qwen2.5 0.5B, revisions raised the score from **15/36 to 36/36** at the same **30 model calls**. In the earlier SmolLM2 run, enabling revisions recovered six answers across 36 matched trials, raising the score from **27/36 to 33/36** at the same **30 model calls**. One wrong-topic quotation persisted in both arms. [Paired benchmark](BENCHMARK_RESULTS.md#paired-real-model-recovery)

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

Show the contradictory-draft row and the replacement graph, then show the unrecoverable control. Close with the comparison in the Results section. For a fully configured local model, image, or audio demo, follow the [provider walkthrough](DEMO_GUIDE.md).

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
