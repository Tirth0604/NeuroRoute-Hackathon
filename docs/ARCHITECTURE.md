# Architecture

~~~mermaid
flowchart LR
  Request --> Analyzer --> Planner
  Registry --> Planner
  History --> Planner
  Health[Provider health] --> Planner
  Executor --> Health
  Planner --> Executor
  Executor --> Tools
  Executor --> Retrieval
  Executor --> Providers
  Executor --> Verification
  Verification --> Decision
  Decision -->|revise| Planner
  Decision -->|finish| Response
  Executor --> Trace
  Trace --> History
~~~

The API owns validation and access control. The analyzer extracts deterministic requirements. The planner resolves typed capabilities and scores feasible graphs against the ledger. The executor schedules ready nodes, reuses successful work across revisions and emits trace events. The verification signal controls whether evidence warrants acceptance. SQLite holds execution summaries and operational history.

~~~mermaid
sequenceDiagram
  Client->>API: Submit request
  API->>Planner: Requirements and remaining budget
  Planner->>Executor: Validated graph
  Executor->>Verifier: Candidate and evidence
  Verifier-->>API: Decision signals
  API-->>Client: Terminal response and trace
~~~

~~~mermaid
stateDiagram-v2
  [*] --> Planning
  Planning --> Executing
  Planning --> Abstained
  Executing --> Verifying
  Executing --> Planning: recoverable failure
  Verifying --> Accepted
  Verifying --> Planning: budget permits revision
  Verifying --> Abstained
~~~

Separate storage from planning, and cap per-request and server concurrency. Local deployment favors single-process operation and bounded in-memory retrieval. A shared queue and durable document index are future scaling options.

## Boundaries and failure behavior

- The API validates authorization, request size and attachment shape. The engine receives normalized inputs and a request-local ledger. User text and provider output cannot register tools.
- The analyzer supplies capability requirements. The planner reads contracts and past observations and produces a topologically ordered graph. The executor owns scheduling, intermediate outputs and deadlines.
- Provider health is runtime state, separate from learned history. Three provider faults in a row pause a model, and one later request tests whether it recovered.
- Invalid output or a timeout can trigger another feasible graph. If that graph fails too, the best earlier answer that was only unsure is released as unverified. Only successful identical dependency paths may be reused. The engine terminates when a candidate is accepted or an attempt or budget limit is reached.
- The verifier uses executed evidence and typed results. Retrieved text crosses the provider boundary as untrusted data. Citation and entailment checks run independently of the generation provider.
- Job state lives in process memory. SQLite stores sanitized summaries and operational observations. Graph IDs, timing, failures, resource use and dispositions remain inspectable.

In-process planning and execution simplify contracts and CPU deployment. Uploaded documents and live jobs remain local to one worker. Optional providers have separate execution lifecycles and their own resource limits. See [known limitations](KNOWN_LIMITATIONS.md).
