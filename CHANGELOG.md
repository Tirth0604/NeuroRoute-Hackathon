# Changelog

## Unreleased

### Fixed

- Fix 20 of the 21 defects found by the 6 December audit and part of the last one. The app now uses all configured models, a timeout no longer disables a model, complex requests fit their deadline, usable answers survive a failed escalation, and token confidence is no longer reported as verification. [ADR 012](docs/adr/ADR-012.md)
- Use Qwen2.5 0.5B and 1.5B, solve word problems in steps the calculator rechecks, and mark a document quote as verified only when it states the requested fact. Rerun all live benchmarks. [ADR 013](docs/adr/ADR-013.md)
- Run Qwen3 4B on the laptop GPU, trust the small model only when it is surer, warn about questions on current events, label benchmark models the way the app does, and rerun all live benchmarks. [ADR 014](docs/adr/ADR-014.md)
- Learn which model gets the first try, compare execution plans, calibrate answer confidence and accept Right and Wrong feedback. [ADR 015](docs/adr/ADR-015.md)
- Start easy questions on the 360M model, send multiple-choice questions to the strongest model, and retrain the analyzer on short hard questions.
- Add a live comparison with a fixed pipeline, model health, budget use and a plain explanation of each route to the dashboard.

### Changed

- Lead the README, submission brief and benchmark results with dynamic routing against the full pipeline, measured on the current code with both local models. Keyword rules move to an ablation.
- Show model calls and estimated cost per policy in the dashboard's benchmark table.
- Shorten the README to the problem, architecture, headline results chart and how to run it.
- Upgrade FastAPI to the Python 3.10-compatible 0.162 series and require Starlette 1.3.1–1.7.x to resolve the dependency audit findings. The previous FastAPI 0.115 pin caused fresh installs to pull a vulnerable Starlette 0.46 release; the original Starlette 1.x regression requires a fresh CI test run.
- Align the container smoke check with the current dashboard heading.
- Expose model and tool call budgets in the dashboard and use separate independent-verifier support and contradiction thresholds.

- Reconciled all 22 master prompt sections and eight implementation phases against explicit acceptance criteria.

### Added

- Add a third model tier, SmolLM2 1.7B on port 11440. Unsure answers climb from 135M to 360M to 1.7B, complex requests start on the strongest model the deadline allows, and the default compute budget rises from 20 to 32 units. All live benchmarks were rerun with three models; dynamic routing is 90% and 49% cheaper than the full pipeline on the reference and natural-language suites with higher accuracy, and 22% cheaper but 7 answers less accurate on GSM8K and MMLU. [ADR 011](docs/adr/ADR-011.md)
- Measure median and p95 latency, model calls and cost for each route dynamic routing chooses, and show the tiers in the README.
- Add Easy, Unsure and Hard demo prompts that show a one-call answer, a token-confidence escalation and a direct large-model answer.
- Route multi-step word problems to the analysis path and a stronger model, using a quantity-count feature and 20 word problems written for the training set after the first GSM8K run. Trust the calculator only when its expression uses every number in the request.
- Judge a small model's answer by the probability of its own generated tokens when the provider reports log-probabilities, so escalation needs no second sample. The second-sample agreement check remains for providers without log-probabilities.
- Evaluate the routing policies on 50 GSM8K and 50 MMLU geography test questions, storing only row indices and scores.
- Recognise personal medical, financial and legal advice requests from personal wording next to a domain term, and add 20 sensitivity cases to the natural-language set.
- Escalate easy open-ended requests from the smallest model to a stronger one when two samples of the small model disagree. The default model-call budget rises from 2 to 3 to cover the check.
- Draw each execution graph as connected nodes laid out by dependency depth, show a confidence gauge against the profile's acceptance threshold, and label how the request was routed.
- Index a folder of Markdown documents at startup with `NEUROROUTE_CORPUS_DIR`, and measure retrieval over the project documentation.
- Add a 235-case natural-language evaluation without command prefixes, a rules-versus-learned routing comparison, and an accuracy-against-cost chart.
- Price model tokens per component and report estimated cost per execution. Add a `full` policy that always runs the most expensive eligible graph as a fixed-pipeline baseline. Stop retrying when a retrieval index has no matching evidence.
- Classify requests without command prefixes using a learned task, sensitivity and complexity model, with slot extraction for natural arithmetic and catalog questions. Results report the routing method and confidence.
- Add the first-run guide, local provider readiness, offline trace replay, and a Windows launcher.
- Add source-specific relevance checks and a held-out comparison of cold and learned routing.

- Add a responsive inference workspace with automatic profile selection, live model labels, indexed text queries, and reduced-motion support.
- Prioritize and enforce explicitly requested source chunks in grounded runs.

- Add a live dashboard comparison for revision budgets, per-attempt resource traces, and a paired local-model recovery benchmark.

- Add a judge-ready submission brief and a reproducible comparison of routing policies under injected failures.

- llama.cpp prompt token preflight, cancellable generation streams and failure accounting for reserved tokens.
- Budgeted calculator and catalog escalation from validated model proposals.
- Configurable application JSON logs, CI dependency advisory checks and repeatable ambiguity and media benchmarks.

- Coarse request domain labels and modality inference from supported attachments and explicit prompt prefixes.

- Typed API response contracts, graph selection score explanations and dashboard metrics for recent executions.
- A parallel catalog comparison demo and a repeatable sustained HTTP/SQLite runner.

- Component contract schemas, explicit startup availability, resource estimates and per-task observed reliability through the registry API.

- Concurrent HTTP inference capacity and recovery regression.

- Budgeted independent ONNX entailment verification, multi-scope calibration reports and a requirement-by-requirement audit.

- Optional PNG visual question answering and executed-evidence quote checks for grounded model responses.

- Opt-in lexical confidence calibration with held-out Brier and calibration-error reporting.
- Bounded PNG OCR and WAV transcription with opt-in local providers and dashboard uploads.
- Optional Nomic embeddings for paraphrase retrieval with a bounded, invalidating corpus cache.

- Architecture, engineering rules and evaluation protocol.
- Capability-based graph search, shared compute budgets, parallel execution, heuristic verification and bounded replanning.
- Calculator, structured catalog, document retrieval, optional Ollama and llama.cpp providers.
- FastAPI endpoints, same-origin dashboard, live polling and persisted sanitized execution telemetry.
- Local benchmark runner and Docker and CI configuration.

### Security

- Bounded request bodies, tool allowlisting, loopback provider endpoints and optional bearer authentication.
