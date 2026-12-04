# Budget optimization

The planner checks prospective model calls, tool calls, compute units and critical-path time against the remaining ledger. The executor reserves individual calls and units before dispatch. A revision inherits any costs incurred by earlier failed attempts.

Each model component carries a per-1k-token price, and the ledger reports `estimated_api_cost_usd` from the tokens each component used. The defaults (0.0001 and 0.0006 USD per 1k tokens for the small and larger tier) are illustrative hosted-model prices, not fees paid by the local providers. Set `NEUROROUTE_MODEL_PRICES` to your own prices, or to `0,0` to report direct local fees only.

When a retriever returns no matching chunk, the planner drops every remaining graph that uses the same retrieval index, because those retrievers share the same ranking. It then abstains with `no_matching_evidence` instead of paying for further attempts.

For llama.cpp, the adapter counts the same chat payload it will send to generation. If the prompt leaves no room for output, generation is refused. Otherwise the provider receives an output ceiling that fits after the prompt. If a dispatched stream fails before returning valid usage, the engine charges the reservation. Model nodes run one at a time within an execution, so two generation nodes cannot claim the same remaining tokens.

The request deadline includes preflight and generation. Cancellation closes the provider connection. The pinned llama.cpp build released its inference slot in the real provider smoke test. See [known limitations](KNOWN_LIMITATIONS.md) for adapter-specific budget support.
Track elapsed time, model and tool calls, provider-reported tokens, output limits and weighted compute units. Reserve calls and estimates before dispatch. Set a generation token limit with the provider and reject over-budget completions. Local inference has zero API spend and still consumes compute. Speed, balanced and quality profiles adjust latency and resource penalties and verification thresholds.
