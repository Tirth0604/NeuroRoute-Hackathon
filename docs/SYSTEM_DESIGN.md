# System design

| Boundary | Input | Output or failure |
| --- | --- | --- |
| Request admission | Validated payload and caller limits | Execution ID, or a typed validation or capacity error |
| Analysis and planning | Request facts, registry, ledger and learned operational estimates | Valid, ranked graphs, or an explicit no-plan reason |
| Node execution | Validated dependencies and remaining budgets | Typed output, usage and a sanitized outcome event |
| Verification and revision | Candidate output and executed evidence | Accept, reject, authorized tool proposal, or abstain |
| Persistence | Redacted execution outcome | Durable execution summary and operational observations |

A model can propose a new local tool only through the defined marker. The engine takes the argument from the original request, rechecks graph permissions and applies the same ledger. A rejected proposal exposes neither its body nor the execution arguments.

SQLite and the provider runtimes stay outside the graph planner. See [graph execution](GRAPH_EXECUTION.md), [budget optimization](BUDGET_OPTIMIZATION.md) and [data model](DATA_MODEL.md).
A request runs against a shared registry snapshot and a private resource ledger. Branches at the same topological level can run concurrently. The planner excludes attempted graphs and completed nodes are reused only when the component and dependency provenance match. Failures remove the affected path from subsequent planning. The client sees structured events and a terminal reason.
