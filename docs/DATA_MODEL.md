# Data model
Request records hold transient input text, modality, profile and resource limits. Execution records store opaque IDs, sanitized graph revisions and timing, outcome, termination reason and usage. Component history holds latency and operational success aggregates. Answer text and retrieved body text live in request memory.

| Record | Key | Lifetime and contents |
| --- | --- | --- |
| Inference request | Execution ID assigned at admission | Raw text and decoded attachment exist only during processing. Profile and budget constrain planning. |
| API job | Execution ID | Bounded in-memory job snapshots expose progress and the final answer while retained. |
| Execution summary | Execution ID | SQLite stores structured task, domain, modality, graph revisions, usage, verification and termination. Older entries can omit newly added fields. |
| Observation | Task and component ID | SQLite stores smoothed latency and operational success and restores the estimates on startup. |
| Document | Caller-provided document ID | The bounded process-local corpus stores chunks. Search results use document and chunk identifiers. |

The store writes the execution summary and observation updates in the same transaction. Retrieval evidence and generated answer text stay outside durable execution records.
