# Budget optimization

The planner checks prospective model calls, tool calls, compute units and critical-path time against the remaining ledger. The executor reserves individual calls and units before dispatch. A revision inherits any costs incurred by earlier failed attempts.

For llama.cpp, the adapter counts the same chat payload it will send to generation. If the prompt leaves no room for output, generation is refused. Otherwise the provider receives an output ceiling that fits after the prompt. If a dispatched stream fails before returning valid usage, the engine charges the reservation. Model nodes run one at a time within an execution, so two generation nodes cannot claim the same remaining tokens.

The request deadline includes preflight and generation. Cancellation closes the provider connection. The pinned llama.cpp build released its inference slot in the real provider smoke test. See [known limitations](KNOWN_LIMITATIONS.md) for adapter-specific budget support.
Track elapsed time, model and tool calls, provider-reported tokens, output limits and weighted compute units. Reserve calls and estimates before dispatch. Set a generation token limit with the provider and reject over-budget completions. Local inference has zero API spend and still consumes compute. Speed, balanced and quality profiles adjust latency and resource penalties and verification thresholds.
