# Confidence model

The verifier first rejects blank responses, then validates requested JSON objects using a nonempty answer field. Deterministic output comes directly from bounded calculator or catalog code. Grounded outputs must cite observed source IDs and clear a retrieval-strength threshold. Lexical similarity helps assess retrieval coverage. Grounded model answers must give each verbatim excerpt on its own line prefixed with its source identifier. NeuroRoute checks each excerpt against the cited chunk in the executed graph. Attribution alone does not establish entailment or answer relevance.

General model output receives a heuristic acceptance score and the answer_correctness_unverified indicator. Sensitive prompts abstain because the service lacks an independent correctness check. Provider self-reports never enter the score. Independent semantic verification remains future work. The opt-in calibration below covers lexical extraction only.

## Opt-in lexical calibration

Run python -m benchmarks.calibration --output calibration-local.json to reproduce the labeled fixture evaluation. Setting NEUROROUTE_CALIBRATION_FILE to that report adds calibrated_probability to accepted lexical extractive responses whose scores fall within the fitted range. The original heuristic confidence and acceptance thresholds remain available. The mapping is fitted with monotonic pooling and Laplace smoothing, then scored on a disjoint fixture corpus. Treat it as experimental until validated on representative labeled traffic.
