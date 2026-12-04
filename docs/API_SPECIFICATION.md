# API specification

OpenAPI describes the execution, graph, trace, component, metrics, benchmark and document responses. The async response documents its Location header. Trace events allow event-specific fields so clients can continue reading historical executions. Graph revisions include the selected plan's quality prior, latency, risk and compute penalties, plus feasible and budget-rejected candidate counts. Older persisted revisions may omit the rationale.

The recent metrics panel reports acceptance and replanning as shares of completed executions, and verification passes as a share of executions where verification ran. These operational metrics do not represent benchmark accuracy.

OpenAPI is served at /docs and /openapi.json. POST /v1/inference accepts text, profile (auto, speed, balanced or quality), modality (text, image, vision or audio), and an optional budget object with timeout_ms, units, tokens, models, tools and revisions. Values are bounded by the OpenAPI schema. Responses contain status, termination reason, answer where available, sources, graph revisions, verification, tokens and trace events.

The API defaults to balanced when the profile is omitted. The dashboard defaults to automatic, which picks speed for simple text and quality for analytical, document and media tasks. Short general requests place extra weight on compute without changing the caller's hard limits. Omit modality to infer it from an explicit media command or the attachment. Text extraction requests favor OCR on PNG while visual description or color questions select vision. The chosen profile and available display names for model weights appear in the graph.

When a structurally valid answer is released without an independent correctness signal, verification status is `unverified` and confidence is null. These releases count as accepted requests but do not count as verification attempts.

For paired runs, send `use_history: false` in both requests and change only `budget.revisions`. Both runs ignore learned observations for selection and leave those observations unchanged. The service still stores redacted execution summaries. Each completed graph emits an `attempt_finished` trace event with the revision, wall-clock attempt time in `attempt_elapsed_ms`, and `model_calls` charged in that attempt. Historical traces can omit these events.

POST returns the terminal JSON response by default. Send Prefer: respond-async to receive 202, then poll the Location header for live events and terminal state. GET /v1/executions/{id}/graph and /trace inspect particular parts of the record. SQLite records omit answer text and preserve the sanitized trace.

GET /v1/components shows the available capabilities. GET /v1/metrics summarizes the last 200 completed executions. GET /v1/benchmark returns the checked-in measured report when present. POST /v1/documents indexes a validated ID and body in the current process. /health and /ready are unauthenticated probes. Set NEUROROUTE_API_TOKEN to require a bearer token on /v1 routes. POST bodies require Content-Length. Document ingestion is capped at 48 kB. Inference permits a separately bounded attachment.

## Media attachments

The component registry includes capability identifiers, dataclass JSON schemas for request and output contracts, dependency kinds, estimated latency, timeout, local call and compute requirements, and per-task observed operational reliability. Availability means registered following startup discovery or configuration. Runtime failures appear in observations. Memory requirements are unknown and reported as null. Each component lists `usd_per_1k_tokens`, and execution usage reports the estimated cost of the tokens used at those prices. Operational success reflects execution outcomes rather than independently scored answer correctness.

For image, vision or audio set attachment_base64 to the encoded file bytes. PNG supports at most 4 million pixels with each side at most 4096 pixels. WAV supports 16-bit mono PCM at 16 kHz for up to 15 seconds. Attachments are capped at 512,000 bytes before encoding. Invalid files return 422. The API accepts media only with a corresponding configured provider. It executes recognition as a graph node, with OCR using tool budget and transcription using model budget. Attachments and recognized text are ephemeral. Media confidence is a heuristic.
Use modality vision for visual questions through a configured llama.cpp model. Use image for OCR. Both accept the same bounded PNG attachment.

If an attachment is present and the modality field is omitted, the API identifies PNG or RIFF/WAVE from the decoded header and runs the same format checks as an explicit modality. PNG defaults to OCR. For visual questions, use the explicit vision modality.

When modality is omitted, the request prefixes `OCR:`, `Transcribe:` and `Visual question:` also select the corresponding modality. Explicit modality takes precedence. The execution reports the inferred modality and a coarse domain label for catalog, arithmetic, corpus, media, sensitive, software or general requests.
