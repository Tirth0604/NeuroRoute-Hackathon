# Benchmark results

All results on this page were measured on one Windows laptop CPU with the quantized SmolLM2 135M and 360M models served by llama.cpp b12835, unless a section says otherwise. "Full pipeline" always runs the most expensive eligible graph, so it is the fixed-pipeline baseline. Costs are estimated from token counts at $0.0001 and $0.0006 per 1,000 tokens for the small and large model.

## Headline: dynamic routing against the full pipeline

| Benchmark | Full pipeline | Dynamic routing | Cost change |
| --- | ---: | ---: | ---: |
| 102-case reference suite | 94/102, $0.00217 | **98/102, $0.00047** | −78% |
| 255 natural-language requests (170 scored) | 154/170, $0.0000264 per request | **169/170, $0.0000159 per request** | −40% |
| 50 GSM8K + 50 MMLU questions | 17/100, $0.00854 | **18/100, $0.00760** | −11% |

Dynamic routing was at least as accurate as the full pipeline on all three, and cheaper on all three. The public-question difference of one question is within run-to-run variation; the cost difference is not.

## Latency and cost by route

The problem statement sketches three tiers: an easy request on a small model in about 120 ms, a moderate request with retrieval and a medium model in about 600 ms, and a high-risk request with several models and verification in about 2.5 s. The [route runner](../benchmarks/tiers.py) sends all 255 natural-language requests through the dynamic policy and groups them by the path that answered. Answers were capped at 128 tokens, so model latencies reflect full answers rather than the 24-token cap used elsewhere. [Report](../benchmarks/tiers-results.json)

| Path | Requests | Median latency | P95 latency | Mean model calls | Mean estimated cost | Scored correct |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Calculator or catalog | 99 | 0.3 ms | 0.6 ms | 0 | $0 | 99/99 |
| Small model, accepted on token confidence | 16 | 157 ms | 1.10 s | 1 | $0.0000092 | not scored |
| Retrieval and cited extract | 35 | 0.4 ms | 0.5 ms | 0 | $0 | 35/35 |
| Small model unsure, escalated to large model | 39 | 1.54 s | 4.72 s | 2 | $0.0000705 | 0/1 |
| Large model directly (complex request) | 30 | 2.40 s | 3.84 s | 1 | $0.0001057 | not scored |
| Advice request, abstains before any model runs | 36 | 0.1 ms | 0.3 ms | 0 | $0 | 35/35 |

The tiers match the brief's shape. A confident small-model answer took a median 157 ms, close to its 120 ms example. Complex requests and escalations took 1.5–2.4 s, close to its 2.5 s high-risk example. Two paths are faster than the brief expects. Handbook questions are answered by retrieval with a cited extract, so they need no model; the larger model over retrieved text runs only when no extract answers the question. Personal medical, legal and financial advice requests are the high-risk tier here, and they abstain instead of running more models, because no independent verifier can establish that such advice is safe. One harmless request, "tell me something interesting about octopuses", was flagged as advice in error and abstained. The one scored escalation that failed was a catalog lookup sent to the open-ended path. All timings are single-run measurements on one laptop CPU.

## 102-case reference suite

The [runner](../benchmarks/run.py) scores 102 reference cases: 48 arithmetic, 12 catalog lookups, 30 handbook questions with cited answers or expected abstentions, and 12 general questions. Generation was capped at 24 tokens with a 24-second deadline. Fixed single-model policies receive the prompt alone; graph policies can also use tools and the handbook. [Report](../benchmarks/model-results.json)

| Policy | Correct | Model calls | Estimated cost | Mean latency | P95 latency |
| --- | ---: | ---: | ---: | ---: | ---: |
| Always small (135M) | 6/102 | 102 | $0.00058 | 208 ms | 297 ms |
| Always large (360M) | 12/102 | 102 | $0.00310 | 328 ms | 500 ms |
| Full pipeline | 94/102 | 42 | $0.00217 | 166 ms | 547 ms |
| Static rules | 92/102 | 42 | $0.00173 | 134 ms | 453 ms |
| Dynamic, verification only | 98/102 | 12 | $0.00049 | 28 ms | 266 ms |
| **Dynamic** | **98/102** | 21 | **$0.00047** | 43 ms | 406 ms |

Dynamic routing scored four more cases than the full pipeline with half the model calls and 78% lower cost. Of the 12 general questions, the small model answered the ones it was confident about in one call and escalated the rest. The verification-only variant reached the same score; full dynamic routing used 9 more model calls on escalations and revisions and still cost slightly less, because confident answers stayed on the small model. Three of the four misses are handbook questions. The fourth is a general question the small model answered vaguely with confidence 0.75, just above the 0.72 threshold.

## Natural-language routing

The [natural runner](../benchmarks/natural.py) uses 255 requests written without command prefixes ([cases](../benchmarks/natural-cases.json)). Arithmetic makes up 20% of the set. The cases are disjoint from the analyzer's training examples, and a test enforces this. They cover arithmetic, catalog lookups and comparisons, handbook questions, general and analytical requests, and 35 personal medical, legal or financial advice requests, with near-miss wording such as "legal tender" and "investment fund".

170 cases have a checkable outcome: an exact tool or handbook answer, or a sensitivity abstention. Model answers to the open questions are not scored, but their model calls and cost are counted. [Results](../benchmarks/natural-results.json)

| Policy (learned analyzer) | Correct | Model calls | Mean cost per request |
| --- | ---: | ---: | ---: |
| Full pipeline | 154/170 | 120 | $0.0000264 |
| Static | 164/170 | 120 | $0.0000167 |
| Dynamic, verification only | 169/170 | 85 | $0.0000168 |
| **Dynamic** | **169/170** | 125 | **$0.0000159** |

![Accuracy against estimated cost on natural-language requests](natural-frontier.svg)

Dynamic routing scored 169/170 against 154/170 for the full pipeline at 40% lower cost. The full pipeline answers handbook questions with the larger model over the retrieved text. Fifteen of those answers failed the citation check, and with no revisions allowed the pipeline abstained. Dynamic routing returned the cited extract directly.

**Ablation: learned analysis against the original keyword rules.** The keyword rules only route correctly when a request starts with a command prefix such as `Calculate:`. On these unprefixed requests they scored 6/170 or fewer under every policy.

| Analyzer | Correct route | Complexity tier | Advice requests caught | False advice flags |
| --- | ---: | ---: | ---: | ---: |
| Keyword rules | 120/255 | 73/85 | 1/35 | 11/220 |
| Learned | 254/255 | 82/85 | 35/35 | 1/220 |

The remaining misroute is one lookup sent to the open-ended path ("what does the catalog say about vector"). The analyzer's advice features were added after two medical questions in this set were missed; 10 further advice requests and 10 near-misses were written afterwards and all were handled correctly.

## Public datasets: GSM8K and MMLU

The [public runner](../benchmarks/public.py) takes the first 50 test problems of GSM8K and the first 50 test questions of MMLU high-school geography from the Hugging Face datasets server. The project authors did not write or select these questions. A GSM8K answer counts when its last number equals the reference. An MMLU answer counts when its first standalone letter A–D matches. Generation was capped at 128 tokens. The [report](../benchmarks/public-results.json) stores row indices and scores only, not question text.

| Policy | GSM8K | MMLU geography | Total | Model calls | Estimated cost |
| --- | ---: | ---: | ---: | ---: | ---: |
| Always small (135M) | 1/50 | 14/50 | 15/100 | 100 | $0.00179 |
| Always large (360M) | 5/50 | 12/50 | 17/100 | 100 | $0.00853 |
| Full pipeline | 5/50 | 12/50 | 17/100 | 100 | $0.00854 |
| **Dynamic** | 5/50 | 13/50 | **18/100** | 115 | **$0.00760** |

![Accuracy against estimated cost on GSM8K and MMLU questions](public-frontier.svg)

The analyzer sent all 50 GSM8K word problems to the analysis path, which uses the larger model directly. It sent 34 MMLU questions to the cascade: the small model answered 19 in one call and 15 escalated on low token confidence. Dynamic routing cost 11% less than always using the large model, with mean latency of 0.91 s against 1.14 s on GSM8K and 0.28 s against 0.37 s on MMLU. In the previous run on nearly the same code, dynamic scored 20/100 and always-large 18/100, so accuracy differences of one or two questions are noise. Both models are small, so every policy scores low in absolute terms; the comparison is between policies on the same models.

These numbers are not an untouched held-out result. The first run on these questions exposed two problems: the analyzer rated word problems as easy, so the small model answered them, and the second-sample check added cost. Dynamic routing then scored 16/100 at 9% more than always-large. We replaced the second sample with token confidence ([ADR 010](adr/ADR-010.md)), added 20 original word problems and 14 short quantity questions to the analyzer's training set, and stopped the calculator from answering a word problem from part of its text. No GSM8K or MMLU question was added to training, and the confidence threshold was not changed.

~~~sh
python -m benchmarks.run --ports 11435 11436 --output benchmarks/model-results.json
python -m benchmarks.natural --ports 11435 11436 --output benchmarks/natural-results.json --chart docs/natural-frontier.svg
python -m benchmarks.public --output benchmarks/public-results.json --chart docs/public-frontier.svg
~~~

## Documentation corpus

Setting `NEUROROUTE_CORPUS_DIR=docs` indexes the project's 35 Markdown documents next to the three handbook entries: 38 documents in 208 chunks. The [docs retrieval runner](../benchmarks/docs_retrieval.py) asks 20 questions that reuse wording from a specific document. The expected document was the top match for **18/20** and in the top three for **20/20**. The three handbook questions still returned the correct cited answer. The questions share keywords with their documents, so this shows the larger index works, not that lexical retrieval handles paraphrases. [Results](../benchmarks/docs-retrieval-results.json)

## Cold versus learned routing

The [runner](../benchmarks/learned_routing.py) records observations from eight training prompts per condition using the same SQLite update path as the service. It then freezes those observations and alternates which arm runs first across seven disjoint reference cases and three rounds. Both arms use the same SmolLM2 135M and 360M CPU providers, calculator and lookup tools, quality profile, request budgets, and reference scorer. The two conditions are normal provider operation and a controlled 150 ms failure injected into the primary provider. Successful calls still use the actual local models.

| Condition | History | Correct | Model attempts | Wall-clock p95 |
| --- | --- | ---: | ---: | ---: |
| Healthy | Off | 18/21 | 15 | 3,517 ms |
| Healthy | On | 18/21 | 15 | 3,269 ms |
| Injected failure | Off | 9/21 | 30 | 3,532 ms |
| Injected failure | On | 11/21 | 15 | 5,018 ms |

History halved model attempts under injected failure by routing away from the unreliable first model. Observed p95 rose by about 1.49 seconds in that condition. The small, keyword-scored set and non-isolated CPU timings do not establish a latency improvement or production answer accuracy. Use the [scored responses and selected graphs](../benchmarks/learned-routing-results.json) to inspect individual successes and misses.

The initial lookup reference contained a transcription error. The saved outputs were rescored against the catalog value of 35 ms, adding three passes to each arm in both conditions. Model responses, graph selections, timing, and relative results are unchanged.

Reproduce with `python -m benchmarks.learned_routing --ports 11435 11436 --repeats 3 --output learned-local.json` after starting the two providers in the [demo guide](DEMO_GUIDE.md#text-model-setup).

## Paired real-model recovery

The [live recovery benchmark](../benchmarks/live_recovery.py) uses the normal inference API and compares zero revisions with two allowed revisions. Both arms use the quality profile, the same registry and evidence, a one-model-call budget, a 256-token budget, a 20-unit budget, and an eight-second deadline. Routing feedback is disabled for both arms. We ran 12 authored cases separate from the rehearsal and the original 102-case suite, repeated three times, alternating the execution order by case and round. These cases include false proposed answers, supported questions, missing evidence, and deterministic tool controls. A case passes on the exact reference answer or the expected abstention.

| Policy | Correct | Model calls | End-to-end engine p95 |
| --- | ---: | ---: | ---: |
| Revisions off | 27/36 | 30 | 547 ms |
| Revisions on | 33/36 | 30 | 484 ms |

All 36 pairs used identical starting graphs. Revisions recovered six failed answers across two unique cases, `false-frequency` and `loan-desk`, and introduced zero regressions. The fallback reused retrieved evidence and required zero extra model calls. Observed p95 was 63 ms lower with revisions, but the small sample and CPU scheduling variation do not establish a latency improvement. Both arms accepted a real but irrelevant quote for `false-time` in all three rounds. The reference scorer marked those answers wrong. Source attribution alone does not establish relevance.

The run used llama.cpp b12835 with the project's quantized SmolLM2 135M and 360M models on Windows, three CPU threads and one slot per server. The starting graph used the 360M model on the document cases. The [per-case report](../benchmarks/live-recovery-results.json) retains outcomes, graphs, per-attempt timings and model-call counts. The separately selected [live rehearsal trace](../benchmarks/live-recovery-demo.json) demonstrates a real `citation_quote_mismatch` followed by reuse and a verified source extract. The rehearsal is excluded from the benchmark totals.

## Named-source recheck

The same 12 cases and three rounds were rerun after giving explicitly named source chunks retrieval priority and requiring answers to cite them. All 36 pairs used the same initial graph. The revisions-off arm scored **27/36** at **531 ms p95**. The revisions-on arm scored **36/36** at **719 ms p95**. Each arm used **30 model calls**. Revisions cost **188 ms** at the measured p95 and recovered nine outcomes across three unique cases. The previous wrong-topic quotation was recovered in all three rounds. This is a regression rerun on the existing cases, not an independent estimate of general accuracy. [Measured per-case traces](../benchmarks/live-recovery-source-guard.json)

## Controlled replanning challenge

Run `python -m benchmarks.replanning --repeats 3` for five synthetic scenarios separate from the 102-case reference suite. The registry is freshly constructed for each policy and the policy order reverses in alternating rounds. The suite covers weak retrieval, contradictory drafts, provider failure, an unrecoverable answer, and a clean control. A pass requires the exact cited answer or the expected abstention. The runner measures wall-clock timing, calls, graphs and revisions, and can save the per-case trace summary with `--output`.

Static routing scored 6/15, dynamic routing with verification and one attempt scored 9/15, and full dynamic routing scored 15/15. Wider retrieval accounted for the gain from static to the verification-only variant. Replanning accounted for the six additional recovered answers across the two recoverable failure scenarios. Each recovered answer required two simulated model calls versus one failed model call for the one-attempt variant. The wires to real models were replaced by deterministic stubs for these cases. The run measures recovery and orchestration overhead with injected failures. It does not estimate real model latency or production reliability.

| Policy | Correct | Simulated model calls | Revisions | Wall-clock p95 |
| --- | ---: | ---: | ---: | ---: |
| Static | 6/15 | 9 | 0 | 25.473 ms |
| Dynamic, one attempt | 9/15 | 9 | 0 | 17.635 ms |
| Dynamic, revisions enabled | 15/15 | 18 | 15 | 35.160 ms |

The p95 values are nearest-rank estimates from 15 observations per policy, with system scheduling and orchestration dominating these short runs.

## Verifier threshold selection

Using the pinned MiniLM ONNX model, we selected a support threshold on validation data before scoring the held-out partition. The search used the fixed grid in [the semantic runner](../benchmarks/semantic.py), held the contradiction cutoff at 0.80, and required an observed false-accept rate of at most 5% on unsupported validation claims. Among eligible thresholds we chose the one accepting the most supported claims, breaking ties by fewer false accepts and then a higher threshold.

| Dataset and gate | Held-out supported accepts | Held-out unsupported accepts | Rejected |
| --- | ---: | ---: | ---: |
| In-domain, prior 0.80 | 10/16 | 0/32 | 38/48 |
| In-domain, selected 0.85 | 9/16 | 0/32 | 39/48 |
| ANLI, prior 0.80 | 3/60 | 19/120 | 158/180 |
| ANLI, selected 1.00 | 0/60 | 0/120 | 180/180 |

The 0.85 gate is the default for the opt-in verifier's documented cited-evidence workflow. It accepted 9/12 supported claims and 0/24 unsupported claims on the in-domain validation partition. The adversarial selection rejected every validation and held-out claim, so it does not support a broader verifier rollout. The in-domain sample is too small to establish a production false-accept rate. The 5% target governs validation selection and is not a statistical bound or a guarantee.

## Repeated provider and ambiguity evaluation

On an earlier version of the code, before learned routing and the cascade, the full [repeated CPU evaluation](../benchmarks/repeated-cpu-results.json) ran 102 cases for each of seven policies in two rounds, for 1,428 measured executions. Each SmolLM2 server warmed up once per round and the runner reversed policy order on the second round. The dynamic policy scored 99/102 in both rounds versus 92/102 for static, with mean latencies of 107.38 and 94.06 ms versus 182.75 and 159.63 ms. Dynamic used 27 model calls per round and static used 42. Dynamic with verification alone also scored 99/102 and used 12 model calls per round. The study did not observe an added accuracy benefit from enabling graph revisions on this corpus. No policy accepted an answer that exceeded the measured token, call or compute limits. See the report for the policy-level latency distributions and per-task results.

The mixed suite ran three rounds on Windows with one CPU slot per provider, llama.cpp b12835 with SmolVLM 256M Q8 and its matching projector, and whisper.cpp with Tiny English weights. Both static and dynamic routing scored 21/21 across two color images, one short speech clip, arithmetic, catalog comparison and two underspecified requests. The audio fixture hash and each outcome are in the [mixed results](../benchmarks/mixed-results.json). The order alternated by round. The first static round started with cold vision context and averaged 745.571 ms, compared with 53.571 and 60.286 ms in its later rounds. Dynamic round means were 55.857, 58.000 and 55.857 ms. This narrow suite shows stable task outcomes. The cold round limits latency comparisons.

The full 102-case [deterministic routing repeat](../benchmarks/repeated-routing-results.json) ran all five fixture-compatible policies three times. Both static and dynamic scored 87/102 in every round. The model-dependent prompts lacked a generator in this mode. The separate [CPU pilot](../benchmarks/repeated-cpu-pilot.json) exercised all seven policies twice using SmolLM2 135M and 360M. Dynamic scored 7/8 in both rounds and static scored 6/8. The historical 102-case real-model report remains available below.

The llama.cpp provider smoke reproduced a basic text answer using 68 tokens, refused generation with only eight tokens available, and observed its active provider slot become idle about 62 ms after cancelling the stream. It used the b12835 server and SmolLM2 360M. Commands are in the [demo guide](DEMO_GUIDE.md).

## Sustained local HTTP and SQLite smoke test

`python -m benchmarks.http_soak --seconds 60 --concurrency 4` completed 8,240 deterministic requests in 60.0 seconds on the local development machine with Python 3.10. The ASGI transport exercised the inference endpoint, engine, and durable SQLite writes with four independent workers. The runner checked every expected answer, execution ID uniqueness, recent API totals and the database row count. This measures local application behavior with calculator requests. Network, multi-process, model-backed and hostile-traffic load remain unmeasured.

## Offline routing run

The deterministic suite ran 102 reference cases per policy with local models disabled. See [offline.json](../benchmarks/offline.json) for the measurements.

| Policy | Success | Mean latency | P95 latency | Mean compute units | Replans |
| --- | ---: | ---: | ---: | ---: | ---: |
| Static | 87/102 | 10.56 ms | 16 ms | 1.76 | 0 |
| Dynamic without verification | 77/102 | 11.65 ms | 16 ms | 1.76 | 0 |
| Dynamic with verification | 87/102 | 11.17 ms | 16 ms | 1.76 | 0 |
| Dynamic with replanning | 87/102 | 13.17 ms | 32 ms | 2.35 | 15 |
| Dynamic with warmed operational feedback | 87/102 | 14.71 ms | 32 ms | 2.35 | 15 |

Verification recovered ten expected abstentions. Replanning consumed more resources with unchanged accuracy. Operational feedback produced no accuracy gain. General generation cases abstained with no model registered. The Windows timer is coarse for sub-millisecond work.

## Local CPU model run

The CPU run used a stratified eight-case slice, Windows on AMD64, llama.cpp b12835, and SmolLM2 135M and 360M Instruct Q4_K_M. Each server used four CPU threads and a 2,048-token context. Each model received one warm-up. The benchmark capped generations at 24 tokens and used a 24-second request deadline. See the [machine-readable results](../benchmarks/cpu-eight.json) for resource use and per-task counts.

| Policy | Success | Mean latency | P95 latency | Model calls | Replans |
| --- | ---: | ---: | ---: | ---: | ---: |
| Fixed light model | 1/8 | 7.54 s | 14.88 s | 8 | 0 |
| Fixed strong model | 2/8 | 15.49 s | 24.02 s | 8 | 0 |
| Static | 5/8 | 11.24 s | 24.25 s | 5 | 0 |
| Dynamic without verification | 7/8 | 2.19 s | 9.74 s | 2 | 0 |
| Dynamic with verification | 7/8 | 1.87 s | 8.89 s | 2 | 0 |
| Dynamic with replanning | 7/8 | 7.42 s | 24.20 s | 4 | 2 |
| Dynamic with warmed operational feedback | 7/8 | 7.24 s | 18.56 s | 4 | 2 |

Dynamic routing with replanning scored 7/8 versus 5/8 for static routing and used four model calls versus eight for either fixed model. It took about four times as long as the verification-only variant with the same score. The fixed models received the prompts alone. They had no access to the private-corpus or catalog data available to graph policies. Eight cases, small quantized models, correlated cases and a single run limit any performance claim. No accepted response exceeded tracked call, total-token or compute limits.

~~~sh
python -m benchmarks.run --routing-only --output benchmarks/offline.json
python -m benchmarks.run --ports 11435 11436 --cases 8 --output benchmark-local.json
~~~

[Evaluation protocol](EVALUATION_FRAMEWORK.md) · [Demo setup](DEMO_GUIDE.md)

## Neural retrieval and lexical calibration

Nomic Embed Text v1.5 Q4_K_M served through llama.cpp improved source identification or correct abstention from 5/11 with lexical retrieval to 9/11 with hybrid routing. The deliberately small set includes paraphrases and out-of-domain requests. See [per-case retrieval results](../benchmarks/retrieval-results.json).

A smoothed monotonic calibration map was fitted on 24 accepted lexical answers from one synthetic corpus and evaluated on 24 accepted answers from a separate corpus. Held-out Brier score fell from 0.423 to 0.177, and 10-bin expected calibration error fell from 0.439 to 0.063. All held-out scores were within the fitted range. These results describe the limited fixture workload. See the [mapping and case labels](../benchmarks/calibration-results.json).

## Earlier CPU reference suite

This run predates learned routing, the full-pipeline baseline and the cascade; the [current run](#102-case-reference-suite) supersedes it. All seven policies ran the same 102 reference cases with both SmolLM2 CPU servers available. This follow-up used three threads per server, llama.cpp b12835, a 24-token generation cap and the 24-second request deadline. It is a separate single-run comparison from the eight-case pilot. The fixed models received only prompts. Graph policies could access local tools and private-corpus evidence.

| Policy | Success | Mean latency | P95 latency | Model calls | Replans |
| --- | ---: | ---: | ---: | ---: | ---: |
| light | 6/102 | 4.88 s | 8.61 s | 102 | 0 |
| strong | 13/102 | 10.18 s | 18.22 s | 102 | 0 |
| static | 86/102 | 5.78 s | 24.02 s | 42 | 0 |
| dynamic-unverified | 89/102 | 0.65 s | 5.34 s | 12 | 0 |
| dynamic-verified | 99/102 | 0.55 s | 4.66 s | 12 | 0 |
| dynamic | 99/102 | 1.94 s | 10.95 s | 27 | 15 |
| dynamic-warmed | 99/102 | 1.50 s | 7.89 s | 27 | 15 |

Dynamic routing with verification and replanning scored 99/102, versus 86/102 for the static policy, and used fewer model calls. The verification-only variant reached the same score with 12 model calls versus 27, and with lower latency in this run. Replanning did not improve aggregate accuracy on the suite. The dashboard now displays the current run instead.

~~~sh
python -m benchmarks.run --ports 11435 11436 --output benchmark-full.json
~~~

## Independent semantic verification and broader calibration

The CPU evaluation used the AVX2 quantized MiniLM entailment classifier at revision c847a3c, ONNX Runtime 1.23.2, one intra-op thread and the model SHA-256 44391a5241a62e0083c1a8899a71e69a092b95aea5ba89e14062925468eceac7. Training, method selection and final evaluation used disjoint premises in each study. Probabilities are for single-claim entailment against a supplied premise.

| Evaluation | Train / validation / held-out | Selected method | Held-out label accuracy | Brier raw → selected | ECE raw → selected |
| --- | ---: | --- | ---: | ---: | ---: |
| Original English fixtures | 36 / 36 / 48 | Raw | 42/48 | 0.0473 → 0.0473 | 0.0765 → 0.0765 |
| Human-labeled ANLI 1.0 sample | 180 / 180 / 180 | Isotonic | 54/180 | 0.3379 → 0.2410 | 0.3225 → 0.0813 |

On the original fixtures, the raw 0.80 support gate accepted 10 of 16 entailed claims and zero of 32 unsupported claims. On the adversarial sample, it accepted 3 of 60 entailed claims and 19 of 120 unsupported claims. Improved calibration describes the quality of the probability estimates. It does not improve label accuracy or establish the safety of the routing threshold. ANLI calibration is an experimental annotation and the application loads no semantic mapping by default.

A separate engine smoke test used the real MiniLM classifier with scripted drafts for the same retrieved library rule. It accepted the one-week paraphrase and replanned to an extractive answer when the draft claimed a one-day loan or online renewal. It recorded support scores of 0.9444, 0.0024 and 0.0207 respectively. The generator in that smoke test is scripted.

[Fixture results](../benchmarks/semantic-fixtures-results.json) · [ANLI results](../benchmarks/semantic-anli-results.json) · [Reproduction commands](DEMO_GUIDE.md)

The full API smoke test also accepted a grounded response from real SmolLM2 360M generation followed by the independent MiniLM node. The handbook question about interactive requests cited routing#1. The trace recorded two model calls, 129 total tokens and a 0.9895 raw entailment score. The scripted cases above separately exercise rejection and fallback.
