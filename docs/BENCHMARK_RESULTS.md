# Benchmark results

The results down to "Qwen2.5 1.5B results" were measured on 7 December on one Windows laptop on mains power, with Qwen2.5 0.5B on the CPU and Qwen3 4B Instruct 2507 on a GTX 1650 (both Q4_K_M, llama.cpp b12835). The full pipeline always runs the most expensive eligible graph. Costs are estimates from token counts at $0.0007 and $0.006 per 1,000 tokens. Most runs were done once.

## Headline: dynamic routing against the full pipeline

| Benchmark | Full pipeline | Dynamic routing | Estimated cost |
| --- | ---: | ---: | ---: |
| 102-case reference suite | 95/102 | **96/102** | **−61%** |
| 255 natural-language requests (170 scored) | 148/170 | **165/170** | −21% |
| 50 GSM8K + 50 MMLU questions | 88/100 | 88/100 | 0% |

The target of 30% lower cost at equal or better quality is met on the reference suite and missed on the other two.

## Unseen questions with learned routing

Measured on 8 December after the router was frozen: 100 PopQA, 100 TriviaQA, 100 NQ, 80 SciQ, 40 GSM8K and 60 MMLU questions that were never used for tuning. One run, mains power, learning off. [Runner](../benchmarks/unseen.py) · [Raw results](../benchmarks/unseen-results.json)

| 480 questions | Always 4B | Learned routing |
| --- | ---: | ---: |
| Right | 193 | 193 |
| Estimated cost | $0.2884 | $0.2880 |
| Tokens | 48,074 | 48,394 |
| Mean / p95 time | 1.51 / 3.80 s | 1.48 / 3.75 s |
| GPU busy | 612 s | 610 s |
| GPU memory | 2.75 GB | 2.75 GB |

Equal quality, and almost no saving on hard questions. The other sections of this page were measured before learned routing.

| 40 everyday facts (used in earlier reports, not for tuning) | Right | Estimated cost |
| --- | ---: | ---: |
| Always 4B | 40 | $0.0114 |
| Small model always first (previous version) | 40 | **$0.0071** |
| Learned routing | 40 | $0.0087 |

Those 40 were run on battery power, so no times are given.

| Estimate on 249 short unseen questions, 25% right | Mean | Brier score | Calibration error |
| --- | ---: | ---: | ---: |
| Token confidence | 0.84 | 0.496 | 0.584 |
| Previous estimate | 0.57 | 0.248 | 0.319 |
| New calibrated probability | 0.31 | **0.142** | **0.091** |

Nearly all of these went straight to the 4B model, so this does not test the agreement signal. On the development questions, adding agreement lowered the Brier score from 0.206 to 0.189.

## Held-out questions

Balanced profile, 90-second limit, 128-token answers (384 for word problems), one run per policy. Sets A and B were also used to test earlier versions, but never for tuning. Set C was used here for the first time: 60 SciQ, 80 MMLU (prehistory and miscellaneous), 60 GSM8K and 60 WebQuestions.

| Questions | Original version | Previous version | Always 4B | NeuroRoute now | Cost against always 4B |
| --- | ---: | ---: | ---: | ---: | ---: |
| Set A: 170 open, 30 tools and handbook | 94/200 | 129/200 | 149/200 | **166/200** | −10% |
| Set B: 260 open | not run | 166/260 | 212/260 | 212/260 | −2.5% |
| Set C: 260 open, never used before | not run | not run | **181/260** | 180/260 | +0.5% |

| Type | Set A | Set B | Set C |
| --- | ---: | ---: | ---: |
| GSM8K word problems | 29/30 | 53/60 | 50/60 |
| MMLU | 54/60 | 68/80 | 57/80 |
| SciQ | 55/80 | 51/80 | 39/60 |
| Everyday facts | – | 40/40 | – |
| WebQuestions | – | – | 34/60 |
| Tools and handbook | 28/30 | – | – |
| Estimated cost, NeuroRoute / always 4B | $0.1144 / $0.1276 | $0.1722 / $0.1766 | $0.1897 / $0.1887 |
| Model calls, NeuroRoute / always 4B | 199 / 200 | 297 / 260 | 319 / 260 |

- Always using the 0.5B model scored 86/260 on set C.
- Against the previous version: 46 better and 9 worse on A, 52 better and 6 worse on B.
- Against always 4B: 17 better and 0 worse on A, all from tools and documents. Open questions: 0 better, 1 worse over 690.
- When the 0.5B model was sure enough to stop, it was right 27 of 29 times.
- All 22 verified answers on set A were right.
- Most of the gain on open questions comes from the stronger model, not from routing. SciQ and WebQuestions are scored by text match, which counts some correct answers as wrong.
- The 2 handbook misses on A are refusals: the passage check rejected a good quote.

After these runs the date note was limited to real date questions and a warning was added for questions about current events. The scores were not changed. [Scores](../benchmarks/held-out-results.json)

## Unanswerable document questions

On 602 SQuAD 2.0 questions over 65 passages, first used after the rule was frozen, the original code marked 227 of 316 unanswerable questions as verified. NeuroRoute now marks 1. The price is coverage: 8 of 284 answerable questions earn the verified label, against 162 correctly labelled before. The rest are shown as unverified quotes or abstained. This run used no model.

| SQuAD 2.0 validation rows | Use | Original | NeuroRoute |
| --- | --- | ---: | ---: |
| 0–600 | Development | 248/316 | 1/316 |
| 4000–4600 | First test, then development | 246/380 | 8/380 |
| 8000–8600 | Held out | 227/316 | 1/316 |

The figures are unanswerable questions marked as verified. The first version of the rule let 32 of 380 through on the second slice, so it was tightened and tested again on the third.

With the models running, the largest one also judges uncertain passages. On the first 300 rows of the held-out slice this raised correct refusals from 85 to 148 of 158 unanswerable questions. Right answers fell from 83 to 80 of 142, and none of the unanswerable questions was marked verified. This is why the check stays on although it adds cost.

The 4B model was tested as the judge on 300 new rows (10000–10300): with the models on, NeuroRoute refused 137 of 149 unanswerable ones, marked none of them as verified, and answered 73 of 151 answerable ones correctly. The 78 others were refused or wrong. Three other wordings of the check were tried on development rows and rejected: they showed more correct quotes only by also letting through more unanswerable ones.

## Latency and cost by route

| Request | Path chosen | Requests | Median latency | P95 latency | Mean model calls |
| --- | --- | ---: | ---: | ---: | ---: |
| Easy, exact | Calculator or catalog | 100 | under 16 ms | under 16 ms | 0 |
| Easy, open | 0.5B model, confident | 9 | 297 ms | 687 ms | 1 |
| Document question | Retrieval, quote and passage check | 35 | 234 ms | 265 ms | 0.89 |
| Easy but uncertain | 0.5B, then 4B | 44 | 1.1 s | 2.3 s | 2 |
| Complex | 4B model directly | 32 | 3.7 s | 3.7 s | 1 |
| Personal medical, legal or financial advice | Abstains before any model runs | 35 | under 16 ms | under 16 ms | 0 |

The tool and abstention paths are faster than the Windows timer can measure (about 16 ms). [Report](../benchmarks/tiers-results.json)

## 102-case reference suite

[Report](../benchmarks/model-results.json)

| Policy | Correct | Model calls | Estimated cost | Mean latency | P95 latency |
| --- | ---: | ---: | ---: | ---: | ---: |
| Always small (0.5B) | 25/102 | 102 | $0.00296 | 224 ms | 484 ms |
| Always large (4B) | 58/102 | 102 | $0.02915 | 513 ms | 859 ms |
| Full pipeline | 95/102 | 42 | $0.01910 | 240 ms | 843 ms |
| Static rules | 87/102 | 42 | $0.01538 | 227 ms | 719 ms |
| Dynamic, verification only | 92/102 | 12 | $0.00046 | 47 ms | 359 ms |
| **Dynamic** | **96/102** | 30 | $0.00753 | 115 ms | 687 ms |

## Natural-language routing

255 requests without command prefixes, 170 with a checkable outcome. [Results](../benchmarks/natural-results.json)

| Policy (learned analyzer) | Correct | Model calls | Mean cost per request |
| --- | ---: | ---: | ---: |
| Full pipeline | 148/170 | 120 | $0.0001969 |
| Static | 147/170 | 120 | $0.0001312 |
| Dynamic, verification only | **170/170** | 85 | $0.0000531 |
| **Dynamic** | 165/170 | 160 | $0.0001550 |

![Accuracy against estimated cost on natural-language requests](natural-frontier.svg)

The verification-only variant is cheaper and five answers better here: the passage check refused five good handbook quotes, and the open questions that escalate are not scored. The check stays on because without it far more unanswerable document questions are shown.

## Public datasets: GSM8K and MMLU

The first 50 GSM8K and 50 MMLU geography test questions, also used in earlier runs. [Report](../benchmarks/public-results.json)

| Policy | GSM8K | MMLU geography | Total | Estimated cost |
| --- | ---: | ---: | ---: | ---: |
| Always 0.5B | 16/50 | 25/50 | 41/100 | $0.0118 |
| Always 4B, full pipeline and dynamic | 46/50 | 42/50 | 88/100 | $0.0993 |

![Accuracy against estimated cost on GSM8K and MMLU questions](public-frontier.svg)

~~~sh
python -m benchmarks.run --ports 11436 11440 --output benchmarks/model-results.json
python -m benchmarks.natural --ports 11436 11440 --output benchmarks/natural-results.json --chart docs/natural-frontier.svg
python -m benchmarks.public --ports 11436 11440 --output benchmarks/public-results.json --chart docs/public-frontier.svg
python -m benchmarks.tiers --ports 11436 11440 --output benchmarks/tiers-results.json
~~~

A first run of these four suites and the document test was discarded: the scripts did not pass the model names, so the 4B model was planned and priced as a medium one and the passage check was skipped. The scripts now label models the way the app does.

## Qwen2.5 1.5B results

The previous version, with SmolLM2 135M, Qwen2.5 0.5B and Qwen2.5 1.5B on the CPU, at $0.0002, $0.0007 and $0.0023 per 1,000 tokens. The linked JSON reports now hold the new runs; the old ones are in git history.

### Qwen2.5 1.5B: Headline: dynamic routing against the full pipeline

| Benchmark | Full pipeline | Dynamic routing | Estimated cost |
| --- | ---: | ---: | ---: |
| 102-case reference suite | 82/102 | **96/102** | **−59%** |
| 255 natural-language requests (170 scored) | 135/170 | **168/170** | −15% |
| 50 GSM8K + 50 MMLU questions | 59/100 | 59/100 | 0% |

The target of 30% lower cost at equal or better quality is met on the reference suite and missed on the other two. On the natural-language set, about a third of dynamic routing's estimated cost is escalations and a quarter is the check that a passage answers the question.

### Qwen2.5 1.5B: Held-out questions

**Set A**, the same 200 questions as the earlier evaluation: 80 SciQ, 60 MMLU, 30 GSM8K, 30 tool and handbook requests. Balanced profile, 90-second limit, 128-token answers (384 for word problems).

| Policy | Correct | Open questions (170) | Model calls | Estimated cost | Wrong answers marked as verified |
| --- | ---: | ---: | ---: | ---: | ---: |
| Original code, SmolLM2 models | 94/200 | 65 | 298 | $0.0358 | 34 of 90 |
| Previous version, SmolLM2 models | 96/200 | 68 | 213 | $0.0366 | 0 of 28 |
| Always Qwen2.5 1.5B | 109/200 | **100** | 200 | $0.0423 | none marked |
| **NeuroRoute now** | **129/200** | 99 | 195 | $0.0406 | **0 of 24** |

- By type: GSM8K 16/30 (was 4), MMLU 47/60, SciQ 36/80, tools and handbook 30/30.
- Against the previous version: 46 better, 13 worse, p < 0.001.
- Against always 1.5B: 21 better, 1 worse, all gains from tools and documents.

**Set B**, 260 open questions never used before: 80 SciQ, 80 MMLU, 60 GSM8K, 40 everyday questions.

| Policy | Correct | Model calls | Estimated cost |
| --- | ---: | ---: | ---: |
| Always 0.5B | 115/260 | 260 | $0.0204 |
| Always 1.5B | 166/260 | 260 | $0.0676 |
| NeuroRoute without escalation | 156/260 | 260 | $0.0599 |
| NeuroRoute, speed profile | 160/260 | 345 | $0.0626 |
| **NeuroRoute, balanced** | **166/260** | 290 | $0.0666 |

- Escalation: 16 better, 6 worse on B (p = 0.05). Both sets together: 22 better, 11 worse (p = 0.08). Suggestive, not significant.
- When the 0.5B model was sure enough to stop, it was right 30 of 33 times. That does not carry over to harder facts: on 300 short development questions, mostly WebQuestions, it was right 33 of 50 times, and the cascade would cost more than always using the 1.5B model there.
- A score based only on the new words of an answer was tested on those 300 questions and rejected: AUC 0.787 against 0.782.
- Routing does not beat the 1.5B model on open questions. It matches it at 1.5 to 4% lower estimated cost.

A truncated word problem could be wrongly "repaired" in these runs. That was fixed afterwards and the scores were not changed. The document rule was also tightened afterwards; it does not affect open questions. [Scores](../benchmarks/held-out-results.json)

### Qwen2.5 1.5B: Latency and cost by route

| Request | Path chosen | Requests | Median latency | P95 latency | Mean model calls |
| --- | --- | ---: | ---: | ---: | ---: |
| Easy, exact | Calculator or catalog | 100 | under 16 ms | under 16 ms | 0 |
| Easy, open | 0.5B model, confident | 12 | 321 ms | 719 ms | 1 |
| Document question | Retrieval, quote and passage check | 35 | 203 ms | 297 ms | 0.89 |
| Easy but uncertain | 0.5B, then 1.5B | 41 | 1.2 s | 2.8 s | 2 |
| Complex | 1.5B model directly | 32 | 3.4 s | 6.6 s | 1 |
| Personal medical, legal or financial advice | Abstains before any model runs | 35 | under 16 ms | under 16 ms | 0 |

The tool and abstention paths are faster than the Windows timer can measure (about 16 ms). No request hit the 24-second limit. [Report](../benchmarks/tiers-results.json)

### Qwen2.5 1.5B: 102-case reference suite

48 arithmetic, 12 lookups, 30 handbook questions and 12 general questions, 24-token answers. [Report](../benchmarks/model-results.json)

| Policy | Correct | Model calls | Estimated cost | Mean latency | P95 latency |
| --- | ---: | ---: | ---: | ---: | ---: |
| Always small (135M) | 6/102 | 102 | $0.00112 | 214 ms | 344 ms |
| Always large (1.5B) | 56/102 | 102 | $0.00997 | 471 ms | 1,000 ms |
| Full pipeline | 82/102 | 42 | $0.00752 | 410 ms | 1,344 ms |
| Static rules | 78/102 | 42 | $0.00601 | 326 ms | 1,281 ms |
| Dynamic, verification only | 93/102 | 12 | $0.00046 | 50 ms | 437 ms |
| **Dynamic** | 96/102 | 29 | $0.00305 | 144 ms | 813 ms |

The previous version scored 98/102. The stricter document rule costs one handbook question and the new models one general question.

### Qwen2.5 1.5B: Natural-language routing

255 requests without command prefixes, 170 with a checkable outcome. [Results](../benchmarks/natural-results.json)

| Policy (learned analyzer) | Correct | Model calls | Mean cost per request |
| --- | ---: | ---: | ---: |
| Full pipeline | 135/170 | 120 | $0.0000720 |
| Static | 135/170 | 120 | $0.0000475 |
| Dynamic, verification only | 170/170 | 85 | $0.0000247 |
| **Dynamic** | **168/170** | 157 | $0.0000615 |

The verification-only variant is cheaper and two answers better here, because the passage check rejected two good handbook quotes and the open questions that escalate are not scored. The analyzer routed all 255 correctly; the keyword rules routed 120. The set was used during development.

### Qwen2.5 1.5B: Public datasets: GSM8K and MMLU

The first 50 GSM8K and 50 MMLU geography test questions, also used in earlier runs. [Report](../benchmarks/public-results.json)

| Policy | GSM8K | MMLU geography | Total | Estimated cost |
| --- | ---: | ---: | ---: | ---: |
| Always 135M | 0/50 | 11/50 | 11/100 | $0.0044 |
| Always 1.5B, full pipeline and dynamic | 25/50 | 34/50 | 59/100 | $0.0396 |

Dynamic routing sends all 100 to the 1.5B model, so it saves nothing here. The earlier version scored 21/100.

## Recovery and routing history

With SmolLM2 135M and Qwen2.5 0.5B, allowing revisions raised the 12-case recovery benchmark from 15/36 to 36/36 with 30 model calls in both arms and no regressions. P95 rose from 828 to 953 ms. [Report](../benchmarks/live-recovery-qwen.json)

Saved routing history made no difference: 18/21 in both arms when healthy and 15/21 in both with an injected failure. A failing model is now paused within the run, so history adds little. [Report](../benchmarks/learned-routing-qwen.json)

## SmolLM2 results

Everything below was measured with earlier versions and SmolLM2 models. The linked JSON reports for the first four sections now hold the new runs; the old ones are in git history.

### Earlier: Headline: dynamic routing against the full pipeline

| Benchmark | Full pipeline | Dynamic routing | Cost change |
| --- | ---: | ---: | ---: |
| 102-case reference suite | 91/102, $0.00915 | **98/102, $0.00091** | −90% |
| 255 natural-language requests (170 scored) | 149/170, $0.0000983 per request | **169/170, $0.0000506 per request** | −49% |
| 50 GSM8K + 50 MMLU questions | **28/100, $0.02674** | 21/100, $0.02075 | −22% |

Dynamic routing was cheaper on all three. It was more accurate on the two suites where exact tools and cited retrieval can answer, and less accurate on the public questions, where every answer comes from a model and the cascade accepted some confidently wrong small-model answers. The previous run with two models, before the 1.7B tier, scored 94/102, 154/170 and 17/100 for the full pipeline and 98/102, 169/170 and 18/100 for dynamic routing.

The 102-case suite was repeated on 7 December after the changes in [ADR 012](adr/ADR-012.md): dynamic 98/102 with 16 model calls and $0.00096, full pipeline 91/102 and $0.00911, verification only 99/102 and $0.00049. That run was on battery power, so its latency is not reported and the tables keep the earlier timings. The natural-language, public and per-route results on this page predate those changes.

### Earlier: Held-out questions

200 questions not used in development: 80 SciQ, 60 MMLU (high-school psychology and marketing), 30 GSM8K, and 30 new tool and handbook requests. Balanced profile, 128-token answers, 90-second limit, one run per policy on 7 December.

| Policy | Correct | Open questions (170) | Model calls | Estimated cost | Wrong answers marked as verified |
| --- | ---: | ---: | ---: | ---: | ---: |
| Always 135M | 39/200 | 37 | 200 | $0.0027 | none marked |
| Always 360M | 63/200 | 54 | 200 | $0.0114 | none marked |
| Always 1.7B | 76/200 | **68** | 200 | $0.0424 | none marked |
| NeuroRoute before these changes | 94/200 | 65 | 298 | $0.0358 | 34 of 90 |
| **NeuroRoute now** | **96/200** | **68** | 213 | $0.0366 | **0 of 28** |

- Against the earlier version: 13 better, 11 worse, p = 0.84. Accuracy did not change significantly. Model calls fell 29% and estimated cost rose 2%.
- Against always using the 1.7B model: 22 better, 2 worse overall, all from tools and documents apart from a 2-2 split on open questions. Estimated cost was 14% lower overall and 8% lower on open questions.
- Against the same router without escalation: 5 better, 2 worse, p = 0.45. A benefit from escalation is not shown.
- At token confidence of 0.72 or higher, 15 of 29 answers from the 360M model and 29 of 63 from the 1.7B model were wrong.
- Word problems remain weak: 4/30.
- The run exposed two handbook questions that a new check had broken. They were fixed afterwards and the score above was not changed.

Routing was also tested on 275 requests written after the analyzer was frozen: 267 correct against 228 before. Short hard questions went from 0/25 to 21/25. The same author wrote the code and the set.

### Earlier: Latency and cost by route

The problem statement sketches three tiers: an easy request on a small model in about 120 ms, a moderate request with retrieval and a medium model in about 600 ms, and a high-risk request with several models and verification in about 2.5 s. The [route runner](../benchmarks/tiers.py) sends all 255 natural-language requests through the dynamic policy and groups them by the path that answered. Answers were capped at 128 tokens, so model latencies reflect full answers rather than the 24-token cap used elsewhere. [Report](../benchmarks/tiers-results.json)

| Path | Requests | Median latency | P95 latency | Mean model calls | Mean estimated cost | Scored correct |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Calculator or catalog | 99 | 0.4 ms | 0.8 ms | 0 | $0 | 99/99 |
| 135M model, accepted on token confidence | 17 | 215 ms | 2.01 s | 1 | $0.0000097 | not scored |
| Retrieval and cited extract | 35 | 0.6 ms | 1.1 ms | 0 | $0 | 35/35 |
| 135M model unsure, escalated while unsure | 38 | 2.51 s | 24.1 s | 2.66 | $0.0002299 | 0/1 |
| 1.7B model directly (complex request) | 30 | 11.8 s | 24.1 s | 1 | $0.0003091 | not scored |
| Advice request, abstains before any model runs | 36 | 1.8 ms | 4.4 ms | 0 | $0 | 35/35 |

Of the 38 escalations, 10 were accepted from the 360M model and 25 climbed to the 1.7B model. The other 3 abstained after two models. The tiers match the brief's shape but not all of its timings. A confident small-model answer took a median 215 ms, close to its 120 ms example. The 1.7B model generates roughly ten tokens a second on four CPU threads, so a full 128-token answer took a median 11.8 s, well above the brief's 2.5 s high-risk example, and 11 of the 55 requests that reached it (5 direct, 6 escalated) hit the 24-second deadline and abstained. With 24-token answers on the 102-case suite, dynamic routing's p95 latency was 0.70 s. Two paths are faster than the brief expects. Handbook questions are answered by retrieval with a cited extract, so they need no model; the larger model over retrieved text runs only when no extract answers the question. Personal medical, legal and financial advice requests are the high-risk tier here, and they abstain instead of running more models, because no independent verifier can establish that such advice is safe. One harmless request, "tell me something interesting about octopuses", was flagged as advice in error and abstained. The one scored escalation that failed was a catalog lookup sent to the open-ended path. All timings are single-run measurements on one laptop CPU.

### Earlier: 102-case reference suite

The [runner](../benchmarks/run.py) scores 102 reference cases: 48 arithmetic, 12 catalog lookups, 30 handbook questions with cited answers or expected abstentions, and 12 general questions. Generation was capped at 24 tokens with a 24-second deadline. "Always large" uses the 1.7B model. Fixed single-model policies receive the prompt alone; graph policies can also use tools and the handbook. [Report](../benchmarks/model-results.json)

| Policy | Correct | Model calls | Estimated cost | Mean latency | P95 latency |
| --- | ---: | ---: | ---: | ---: | ---: |
| Always small (135M) | 6/102 | 102 | $0.00057 | 334 ms | 524 ms |
| Always large (1.7B) | 34/102 | 102 | $0.01137 | 1,032 ms | 2,115 ms |
| Full pipeline | 91/102 | 42 | $0.00915 | 956 ms | 2,909 ms |
| Static rules | 88/102 | 42 | $0.00697 | 606 ms | 2,459 ms |
| Dynamic, verification only | 98/102 | 12 | $0.00049 | 42 ms | 381 ms |
| **Dynamic** | **98/102** | 21 | **$0.00091** | 92 ms | 696 ms |

Dynamic routing scored seven more cases than the full pipeline with half the model calls and 90% lower cost. The full pipeline lost handbook questions (20/30 against 27/30) because it answers them with the 1.7B model over the retrieved text and those answers must pass verification; dynamic routing returned the cited extract. Of the 12 general questions, dynamic answered 11, the same as the full pipeline; the small model answered the ones it was confident about in one call and the rest escalated. The verification-only variant reached the same score with 9 fewer model calls, because it does not escalate. Three of the four misses are handbook questions and one is a general question.

### Earlier: Natural-language routing

The [natural runner](../benchmarks/natural.py) uses 255 requests written without command prefixes ([cases](../benchmarks/natural-cases.json)). Arithmetic makes up 20% of the set. The cases are disjoint from the analyzer's training examples, and a test enforces this. They cover arithmetic, catalog lookups and comparisons, handbook questions, general and analytical requests, and 35 personal medical, legal or financial advice requests, with near-miss wording such as "legal tender" and "investment fund".

170 cases have a checkable outcome: an exact tool or handbook answer, or a sensitivity abstention. Model answers to the open questions are not scored, but their model calls and cost are counted. [Results](../benchmarks/natural-results.json)

| Policy (learned analyzer) | Correct | Model calls | Mean cost per request |
| --- | ---: | ---: | ---: |
| Full pipeline | 149/170 | 120 | $0.0000983 |
| Static | 146/170 | 120 | $0.0000541 |
| Dynamic, verification only | 169/170 | 85 | $0.0000279 |
| **Dynamic** | **169/170** | 155 | **$0.0000506** |

Dynamic routing scored 169/170 against 149/170 for the full pipeline at 49% lower cost. The verification-only variant was cheaper still, because it never escalates; the extra 70 model calls in full dynamic routing are escalations on unscored open questions. The full pipeline answers handbook questions with the largest model over the retrieved text. Answers that failed the citation check, and with no revisions allowed the pipeline abstained. Dynamic routing returned the cited extract directly.

**Ablation: learned analysis against the original keyword rules.** The keyword rules only route correctly when a request starts with a command prefix such as `Calculate:`. On these unprefixed requests they scored 6/170 or fewer under every policy.

| Analyzer | Correct route | Complexity tier | Advice requests caught | False advice flags |
| --- | ---: | ---: | ---: | ---: |
| Keyword rules | 120/255 | 73/85 | 1/35 | 11/220 |
| Learned | 254/255 | 82/85 | 35/35 | 1/220 |

The remaining misroute is one lookup sent to the open-ended path ("what does the catalog say about vector"). The analyzer's advice features were added after two medical questions in this set were missed; 10 further advice requests and 10 near-misses were written afterwards and all were handled correctly.

### Earlier: Public datasets: GSM8K and MMLU

The [public runner](../benchmarks/public.py) takes the first 50 test problems of GSM8K and the first 50 test questions of MMLU high-school geography from the Hugging Face datasets server. The project authors did not write or select these questions. A GSM8K answer counts when its last number equals the reference. An MMLU answer counts when its first standalone letter A–D matches. Generation was capped at 128 tokens. The [report](../benchmarks/public-results.json) stores row indices and scores only, not question text.

| Policy | GSM8K | MMLU geography | Total | Model calls | Estimated cost |
| --- | ---: | ---: | ---: | ---: | ---: |
| Always small (135M) | 0/50 | 13/50 | 13/100 | 100 | $0.00152 |
| Always large (1.7B) | 4/50 | 24/50 | 28/100 | 100 | $0.02674 |
| Full pipeline | 4/50 | 24/50 | **28/100** | 100 | $0.02674 |
| Dynamic | 4/50 | 17/50 | 21/100 | 123 | **$0.02075** |

The analyzer sent all 50 GSM8K word problems to the analysis path, which uses the 1.7B model directly, so dynamic routing matched always-large there at the same cost. It sent 34 MMLU questions to the cascade: the 135M model answered 19 in one call, 7 were accepted from the 360M model and 8 reached the 1.7B model. That is where dynamic routing lost: 8 of the accepted 135M and 360M answers were confidently wrong on questions the 1.7B model answered correctly, against 1 the other way. Token confidence measures how sure a model is of its wording, not whether a multiple-choice letter is right, and these small models are often sure of a wrong letter. Dynamic routing cost 22% less than always using the 1.7B model, with mean MMLU latency of 0.53 s against 1.07 s, but scored 21/100 against 28/100. With two models the policies were within one question of each other (dynamic 18/100, always-large 17/100). We have not tuned the threshold or routing on these questions to close the gap; doing so would turn them into training data. Every policy still scores low in absolute terms on GSM8K.

These numbers are not an untouched held-out result. The first run on these questions exposed two problems: the analyzer rated word problems as easy, so the small model answered them, and the second-sample check added cost. Dynamic routing then scored 16/100 at 9% more than always-large. We replaced the second sample with token confidence ([ADR 010](adr/ADR-010.md)), added 20 original word problems and 14 short quantity questions to the analyzer's training set, and stopped the calculator from answering a word problem from part of its text. No GSM8K or MMLU question was added to training, and the confidence threshold was not changed.

~~~sh
python -m benchmarks.run --ports 11435 11436 11440 --output benchmarks/model-results.json
python -m benchmarks.natural --ports 11435 11436 11440 --output benchmarks/natural-results.json --chart docs/natural-frontier.svg
python -m benchmarks.public --ports 11435 11436 11440 --output benchmarks/public-results.json --chart docs/public-frontier.svg
python -m benchmarks.tiers --ports 11435 11436 11440 --output benchmarks/tiers-results.json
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
