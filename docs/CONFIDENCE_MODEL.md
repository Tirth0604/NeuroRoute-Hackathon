# Confidence model

For source-specific time and count questions, relevance is a separate check from citation validity. The verifier looks for an answer-shaped value and the question's key terms in a cited sentence. Each supported part of a multi-section question must have a matching sentence. If the current answer is insufficient, the engine can try an extract from the required chunks. The check is conservative and English-only. It can abstain on valid paraphrases or expressions outside its recognized formats.

The verifier first rejects blank responses, then validates requested JSON objects using a nonempty answer field. Deterministic output comes directly from bounded calculator or catalog code. Grounded outputs must cite observed source IDs and clear a retrieval-strength threshold. Lexical similarity helps assess retrieval coverage. Grounded model answers must give each verbatim excerpt on its own line prefixed with its source identifier. NeuroRoute checks each excerpt against the cited chunk in the executed graph. Attribution alone does not establish entailment or answer relevance.

When a stronger model is available and affordable, a general answer from a smaller model gets a self-consistency check. The same model is sampled again at temperature 0.7, and confidence is the share of the shorter answer's content words that the other answer repeats. Below the profile's acceptance threshold, the engine escalates to a model with a higher quality prior. The strongest available model's answer is not self-checked. Other general model output, transcription and visual answers can be released after structural checks. Their verification status is `unverified` and the confidence field is null when there is no independent correctness signal. Sensitive prompts abstain when independent verification is unavailable. Provider self-reports never enter the score. With the optional MiniLM verifier enabled, grounded generation uses an independent claim-source check.

## Opt-in lexical calibration

Run python -m benchmarks.calibration --output calibration-local.json to reproduce the labeled fixture evaluation. Setting NEUROROUTE_CALIBRATION_FILE to that report adds calibrated_probability to accepted lexical extractive responses whose scores fall within the fitted range. The original heuristic confidence and acceptance thresholds remain available. The mapping is fitted with monotonic pooling and Laplace smoothing, then scored on a disjoint fixture corpus. Treat it as experimental until validated on representative labeled traffic.

## Cited-claim semantic verification

The optional ONNX MiniLM classifier evaluates entailment, contradiction and neutrality for up to four cited claims. It runs as its own DAG node and consumes model-call, token, compute-unit and elapsed-time budgets. A contradiction or weak support causes an alternate graph or abstention. Extractive routes remain eligible when the classifier would exceed budget. Claim text and premises stay out of stored traces.

Semantic calibration estimates single-claim support under a labeled distribution. The evaluation fits isotonic and regularized logistic mappings on the training split, chooses on a separate validation split against the raw score, and evaluates once on the held-out split. A mapping must improve validation Brier score by at least 0.002. The raw score remains when there is no qualifying mapping. Lexical answer correctness and semantic entailment are distinct calibration scopes. The bundle can carry either or both maps. Raw entailment and any calibrated entailment probability are reported separately from routing confidence.

This classifier checks what a supplied source supports. Source accuracy, response completeness, unsupported topics and multi-claim answer correctness are outside its measured probabilities. Published evaluations cover original held-out English fixtures and a separate adversarial human-labeled sample. They do not establish representative traffic calibration.

## Signals outside the current verifier

Agreement between multiple generated answers, provider-reported confidence and corpus source reputation do not affect the score. The engine has no independent signal for these inputs. OCR, transcription and vision check output presence and contract shape. Their correctness remains unverified unless assessed against labeled examples outside the inference flow.
