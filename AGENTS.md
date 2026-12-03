# Working on NeuroRoute

Read this file, then rules.md, docs/ARCHITECTURE.md, docs/IMPLEMENTATION_PLAN.md, docs/PROGRESS.md, docs/DECISION_LOG.md and docs/KNOWN_LIMITATIONS.md, in that order. Read the design and tests for the affected feature before editing.

Keep providers, planning, execution and persistence independently testable. Inspect Git status, preserve unrelated work and use conventional milestone commits.

```sh
ruff format --check neuroroute tests benchmarks
ruff check neuroroute tests benchmarks
mypy neuroroute
coverage run --source=neuroroute -m pytest -q
coverage report -m
```

Validate the affected normal API or CLI entry point and relevant failure paths before closing a milestone. Update progress, the changelog and affected documents. Record consequential decisions in an ADR. Record checks actually run and distinguish measured, simulated and pending results.
