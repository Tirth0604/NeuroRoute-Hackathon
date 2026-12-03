# Known limitations

- PNG input supports English text recognition through Tesseract. Audio supports English transcription of short 16 kHz mono PCM WAV files through whisper.cpp. Visual question answering uses an optional local llama.cpp vision model with PNG input. Visual answer correctness is heuristic and CPU inference can exceed the service deadline.
- The default local corpus uses lexical overlap. Configure a loopback embedding service for neural fallback. Ingestion and the vector cache are in memory.
- Confidence drives routing as a heuristic. Optional calibration is validated on lexical fixtures only. The system checks JSON structure, citation membership, retrieval strength and exact quote attribution for grounded model responses. It cannot independently establish arbitrary factual correctness or entailment. Sensitive requests abstain.
- Provider output caps are enforced at generation time. Full input-token usage is reported after generation. A result exceeding the total token budget is rejected, although a provider can already have spent those input tokens. A timed-out local provider may finish work after the HTTP client stops waiting.
- Feedback tracks operational outcomes and latency. A successful provider call does not imply a correct answer.
- API jobs, hosted answers and uploaded documents live in process memory. SQLite stores sanitized metadata without automatic deletion. The handbook's retention example is a fixture.
- Service configuration and traces assume a single API worker. Use TLS, rate limiting and key rotation at the deployment boundary.
