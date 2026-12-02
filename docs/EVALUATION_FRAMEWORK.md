# Evaluation framework

The seeded benchmark generates 102 reference cases covering arithmetic, handbook retrieval, catalog values, factual recall, JSON structure and out-of-corpus abstention. Arithmetic uses exact values, fact and lookup cases match reference words, JSON cases additionally require an answer object, and unsupported corpus queries require abstention. Template variants make observations correlated. The dataset is scoped to engineering behavior.

The light and strong baselines send the full request to one local model. Static applies one complexity-based capability choice without revisions. Dynamic-unverified measures graph selection without acceptance checks. Dynamic-verified adds checks. Dynamic adds bounded replanning. Dynamic-warmed initializes operational estimates from six separate development prompts and freezes them throughout the evaluation. Labels are used only for scoring.

Warm each server once. Execute identically shuffled cases sequentially. Report accuracy, latency, compute units, model calls, token usage, graph size, replans, verification, abstention and budget compliance. Use the CPU profile and exact artifacts described in the demo. The benchmark reports one run per policy. Variability and independent confidence calibration need additional runs and richer labels.
