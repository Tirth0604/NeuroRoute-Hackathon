# Graph execution
Each node has a component key and ordered dependencies. The planner checks node identity, references, contract compatibility, tool policy, cycles and estimated resource bounds. The executor schedules ready nodes using bounded concurrency, validates returned outputs, and applies a request deadline and per-component timeout. A cancelled request cancels its in-flight graph tasks.
