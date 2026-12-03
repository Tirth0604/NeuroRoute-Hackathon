# API specification

OpenAPI is served at /docs and /openapi.json. POST /v1/inference accepts text, profile (speed, balanced or quality), modality (text, image or audio), and an optional budget object with timeout_ms, units, tokens, models, tools and revisions. Values are bounded by the OpenAPI schema. Responses contain status, termination reason, answer where available, sources, graph revisions, verification, tokens and trace events.

POST returns the terminal JSON response by default. Send Prefer: respond-async to receive 202, then poll the Location header for live events and terminal state. GET /v1/executions/{id}/graph and /trace inspect particular parts of the record. SQLite records omit answer text and preserve the sanitized trace.

GET /v1/components shows the available capabilities. GET /v1/metrics summarizes the last 200 completed executions. GET /v1/benchmark returns the checked-in measured report when present. POST /v1/documents indexes a validated ID and body in the current process. /health and /ready are unauthenticated probes. Set NEUROROUTE_API_TOKEN to require a bearer token on /v1 routes. POST bodies require Content-Length. Document ingestion is capped at 48 kB. Inference permits a separately bounded attachment.

## Media attachments

The component registry includes capability identifiers, dataclass JSON schemas for request and output contracts, dependency kinds, estimated latency, timeout, local call and compute requirements, and per-task observed operational reliability. Availability means registered following startup discovery or configuration. Runtime failures appear in observations. Memory requirements are unknown and reported as null. Local API cost is zero. Operational success reflects execution outcomes rather than independently scored answer correctness.

For image, vision or audio set attachment_base64 to the encoded file bytes. PNG supports at most 4 million pixels with each side at most 4096 pixels. WAV supports 16-bit mono PCM at 16 kHz for up to 15 seconds. Attachments are capped at 512,000 bytes before encoding. Invalid files return 422. The API accepts media only with a corresponding configured provider. It executes recognition as a graph node, with OCR using tool budget and transcription using model budget. Attachments and recognized text are ephemeral. Media confidence is a heuristic.
Use modality vision for visual questions through a configured llama.cpp model. Use image for OCR. Both accept the same bounded PNG attachment.
