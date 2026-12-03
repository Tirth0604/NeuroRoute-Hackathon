# Implementation plan

Phases 0–7 are essential and follow the master prompt. Scope and open acceptance criteria are recorded in the [requirements audit](REQUIREMENTS_AUDIT.md).

| Phase | Dependency | Deliverables | Acceptance criteria and required checks |
| --- | --- | --- | --- |
| 0. Research and documentation | Repository inspection | Rules, requirements, research, architecture, ADRs, test and benchmark strategies | Verify §5 documentation content and documentation-first Git history. |
| 1. Foundation | 0 | Packaging, configuration, validation tooling, API foundation and telemetry | Install the package, check lint, formatting and types, and exercise readiness and durable traces. |
| 2. Computational components | 1 | Registry, local models, retrieval, calculator, lookup and contracts | Execute at least three components, check provider discovery and metadata, and demonstrate real local inference. |
| 3. Adaptive inference | 2 | Analyzer, complexity estimator, graph search and validation, budget ledger and executor | Show distinct graphs and exercise invalid contracts, concurrency, budget limits and cancellation. |
| 4. Verification and optimization | 3 | Evidence checks, bounded replanning, termination and operational feedback | Exercise rejected outputs, escalation, safe reuse, abstention and routing changes. Record held-out calibration scope. |
| 5. API and dashboard | 3–4 | Inference contracts, live graph, timeline, metrics and inspector | Verify authentication, success/error response schemas, polling, revisions and visible explanations. |
| 6. Testing and benchmarking | 1–5 | Functional and failure tests, baselines, dataset, measurements and ablations | Check the declared failures and service capacity, exercise supported dataset categories and publish reproducible settings and error analysis. Repeat where practical. |
| 7. Deployment and demo | 5–6 | Docker, CI, setup, examples, verified benchmark report and live scenario guide | Confirm packaged execution and real inference, then reproduce the §17 matrix with visible graph and termination evidence. |

Prioritize the end-to-end CPU path and regression coverage. Optional enhancements include remote providers, GPU acceleration and learned routing. The latency and compute stretch target is evaluated in the benchmark report.
