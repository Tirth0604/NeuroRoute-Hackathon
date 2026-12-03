# Final implementation audit

| Phase | Delivery and validation |
| --- | --- |
| 0 — Research and documentation | Engineering rules, architecture, design decisions and benchmark protocol. |
| 1 — Foundation | Typed Python package, validated API schemas, CI matrix, execution traces and SQLite summaries. |
| 2 — Components | Calculator, catalog lookup, lexical and neural retrieval, local generation, OCR, transcription and an opt-in vision adapter. |
| 3 — Adaptive inference | Capability DAG planning, DAG validation, budget ledger and bounded asynchronous execution. |
| 4 — Verification and feedback | Schema checks, citation and quote checks, bounded replanning, abstention, historical routing adjustments and scoped confidence calibration. |
| 5 — API and dashboard | Playground, execution timeline, graph revisions, resource use, benchmark comparison and trace inspection. |
| 6 — Testing and benchmarks | Failure-injection tests and historical 102-case CPU comparison with fixed baselines and ablations. |
| 7 — Deployment and demo | Packaged Compose launch, hosted container and OCR smoke tests, and reproducible local provider demonstrations. |

The final change checks generated quotes against the actual cached evidence on the executed graph. Its regression case uses a real retrieved source and injects a false statement with a valid citation, then verifies that the engine replans to an extractive answer. Quote checks establish attribution to a retrieved chunk. Independent semantic entailment, general factual verification and representative calibration are future research.

The vision route shares the PNG validation and budget limits of the existing API. The llama.cpp request uses the bounded loopback HTTP transport with environment proxies and redirects disabled. Attachment data stays in request memory. Graph retries remain bounded by the request's deadline and revision budget.

The published CPU comparison predates this final change. Compare [benchmark results](BENCHMARK_RESULTS.md), [demonstration scenarios](DEMO_GUIDE.md) and [known limits](KNOWN_LIMITATIONS.md).
