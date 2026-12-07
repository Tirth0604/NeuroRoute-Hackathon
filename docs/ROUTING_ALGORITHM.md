# Routing algorithm
Extract task signals from length, explicit formats, lexical indicators, tools, and modality. Resolve required evidence and answer contracts from the registry. Enumerate compatible candidates, validate every DAG, reject those exceeding remaining resources, then maximize U = Q - wL*L - wC*C - wR*R. Normalize latency by remaining deadline and resource estimates by request limits. Q is a heuristic prior adjusted by measured operational reliability. Replanning excludes attempted graph signatures and retains evidence with unchanged provenance. No feasible candidate produces a controlled abstention.

Estimate each node's completion time as its execution time plus the maximum completion time of its parents. Reused nodes contribute no additional latency. Use per-task observations when available and the registry prior otherwise. Start quality from the terminal component and adjust it for lightweight-model complexity and evidence quality. Risk is one minus the lowest component reliability, weighted more heavily for sensitive requests. Operational reliability is independent of benchmark accuracy.

```text
requirements = analyze(request)
graphs = construct_compatible_dags(requirements, registry)
while a permitted attempt remains:
    feasible = unattempted graphs that satisfy contracts, permissions and budget
    if feasible is empty: terminate with an explicit reason
    graph = highest_utility(feasible, profile, history, reusable_paths)
    output = execute(graph, shared_ledger)
    if verification passes: return the accepted output
    retain successful outputs keyed by dependency provenance
terminate with controlled abstention
```

An absent capability produces no eligible graph. A valid graph can still exceed the remaining budget. Cycles, forward dependencies, missing components and incompatible contracts are invalid. The analyzer honours explicit command prefixes, then classifies other requests with a learned task, sensitivity and complexity model ([ADR 008](adr/ADR-008.md)). Modality still comes from explicit fields. Under the dynamic policy, an easy open question of up to 10 words starts on the 0.5B model; the speed profile does this for every open question. It escalates while the answer's token confidence is below the profile threshold and a stronger model fits the remaining budget and time. Longer, complex, word-problem and multiple-choice requests go straight to the strongest dependable model. A paused model is left out of planning until its test request succeeds ([ADR 012](adr/ADR-012.md)).
