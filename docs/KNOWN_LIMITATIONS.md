# Known limitations

- Image and audio return an explicit unsupported result. The dashboard accepts a modality declaration.
- The local corpus uses sparse lexical vectors with overlap-based ranking. It has weak paraphrase recall, in-memory ingestion and no neural embedding provider.
- Confidence is heuristic. The system checks JSON structure, citation membership and retrieval strength. It cannot independently establish arbitrary factual correctness or entailment. Sensitive requests abstain.
- Provider output caps are enforced at generation time. Full input-token usage is reported after generation. A result exceeding the total token budget is rejected, although a provider can already have spent those input tokens. A timed-out local provider may finish work after the HTTP client stops waiting.
- Feedback tracks operational outcomes and latency. A successful provider call does not imply a correct answer.
- API jobs, hosted answers and uploaded documents live in process memory. SQLite stores sanitized metadata without automatic deletion. The handbook's retention example is a fixture.
- Service configuration and traces assume a single API worker. Use TLS, rate limiting and key rotation at the deployment boundary.
