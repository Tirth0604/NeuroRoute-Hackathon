# Graph execution
Each node has a component key and ordered dependencies. The planner checks node identity, references, contract compatibility, tool policy, cycles and estimated resource bounds. The executor schedules ready nodes using bounded concurrency, validates returned outputs, and applies a request deadline and per-component timeout. A cancelled request cancels its in-flight graph tasks.

A dependency list is ordered to match the component input contract. Nodes with no unmet dependency can begin in the same wave. The next wave runs after the current tasks finish. A downstream node receives validated outputs associated with its declared dependency sequence.

Execution reserves local budget before dispatch and records actual usage after each result. The cache keys outputs by their full dependency provenance so a revised graph can reuse unchanged work. Failed or incompatible outputs never become usable dependencies. A revision consults the remaining budget, including the cost of previous attempts. Provider-side cancellation limits are listed in [known limitations](KNOWN_LIMITATIONS.md).
