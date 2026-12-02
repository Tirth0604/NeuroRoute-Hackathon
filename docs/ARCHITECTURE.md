# Architecture

~~~mermaid
flowchart LR
  Request --> Analyzer --> Planner
  Registry --> Planner
  History --> Planner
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
