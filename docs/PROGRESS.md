# Progress

**8 December, later:** added learned first-model routing, plan comparison, calibrated confidence and answer feedback. 192 tests pass. [ADR 015](adr/ADR-015.md)

**8 December:** moved the large tier to Qwen3 4B on the GPU and reran the live benchmarks and held-out sets. 185 tests pass. [ADR 014](adr/ADR-014.md)

**7 December:** fixed 20 of 21 audit defects and most of the last one, moved to the Qwen2.5 models, added checked word problems and stricter document answers, and reran the live benchmarks. 183 tests pass. [Results](BENCHMARK_RESULTS.md) · [ADR 012](adr/ADR-012.md) · [ADR 013](adr/ADR-013.md)

## Current Status

- Current phase — acceptance and release validation
- Last completed tasks — provider token preflight and cancellation, authorized tool escalation, structured logs, advisory CI and repeated evaluation
- Current task — acceptance evidence recorded
- Next task — maintain release evidence as providers and dependencies change
- Last completed benchmark — two full CPU rounds across seven policies and 102 requests, plus three mixed media and ambiguity rounds

## Implementation tracker

- [x] Repository initialization and architecture
- [x] Text providers, analyzer and local components
- [x] Planner, executor, budget and verification
- [x] Persistent traces, API and dashboard
- [x] Offline evaluation and eight-case CPU evaluation
- [x] Full real-model reference run
- [x] Packaged container build and smoke test
- [x] Neural retrieval with measured validation
- [x] PNG OCR and WAV transcription with real providers
- [x] Confidence calibration with a separate evaluation set
- [x] Executed-evidence quote verification and replanning regression tests
- [x] Opt-in visual question API, dashboard and live SmolVLM smoke test
- [x] Independent semantic DAG verification with real MiniLM smoke evidence
- [x] Broader calibration with separate fitting, selection and held-out sets
- [x] Requirement-by-requirement audit with partial items recorded

## Validation history

- Guided workspace — added one-click calculator and recorded rescue demo, optional provider readiness, named-source time and count relevance checks, and separate cold-versus-learned evidence.

- Inference workspace — automatic routing verified with the calculator and both SmolLM2 tiers in the live dashboard, plus local text indexing and the recovery comparison. The named-source regression rerun scored 36/36 versus 27/36 with revisions off, with equal model-call counts.

- Live judge comparison — real SmolLM2 quote rejection recovered via cited extraction in the dashboard, with zero additional model calls. The separate paired benchmark recovered six of 36 cases compared with no revisions and recorded all failures.

- Hackathon submission — judge walkthrough, dashboard controls for model and tool calls, and a separate controlled recovery benchmark. The benchmark scored 15/15 for full dynamic routing, 9/15 for one-attempt dynamic routing, and 6/15 for static routing.

- Remaining-requirements pass — 53 tests passed, including budget preflight, stream cancellation, unavailable providers, exhausted revisions, tool exception recovery, tool authorization and JSON log redaction. Ruff, formatting and mypy passed. Coverage was 94% for the engine and 84% overall. The real media repeat scored 21/21 for each policy.

- Phase acceptance review — 38 tests passed on Python 3.10, including HTTP capacity and recovery. Ruff lint, formatting and mypy passed. Coverage was 83% overall and 94% for the engine. See the [phase audit](FINAL_AUDIT.md) for outstanding acceptance criteria.

- The local suite passed 32 tests with 93% coverage of the inference engine. Ruff 0.17.6 and mypy passed.
- GitHub Actions built the container and passed health, dashboard and calculator checks. [Container run](https://github.com/Tirth0604/NeuroRoute-Self-Optimizing-AI-Inference-/actions/runs/46187457531)
- Hosted Tesseract recognized the PNG fixture through the application API. Local whisper.cpp b5907 with Tiny English weights transcribed a four-second reference WAV through the same API. [OCR run](https://github.com/Tirth0604/NeuroRoute-Self-Optimizing-AI-Inference-/actions/runs/46187457604)
- Neural retrieval and calibration results are recorded with per-case evidence. [Benchmark results](BENCHMARK_RESULTS.md)

- The closing implementation passed Python 3.10 and 3.12, the Docker smoke test, OCR and real SmolVLM inference on GitHub. [Final phase audit](FINAL_AUDIT.md)
- A local SmolLM2 instance answered the final text smoke request through the updated transport and reported token usage.

- The real classifier passed the claim-source graph smoke cases. Calibration improved Brier score on ANLI and kept the raw score on the smaller in-domain fixtures. [Measurements](BENCHMARK_RESULTS.md) · [Requirements audit](REQUIREMENTS_AUDIT.md)

## Next Steps

Maintain the supported provider versions and rerun the documented provider and evaluation commands when changing routing, model runtimes or dependency constraints.
