# NeuroRoute

A fixed pipeline spends the same compute on "what is 6 × 7" as on "design a rate limiter". NeuroRoute builds a request-specific inference graph instead. It estimates the task and complexity, chooses tools, retrieval and local models under a time, token and cost budget, checks the answer, and then accepts it, revises the graph or abstains.

~~~mermaid
flowchart LR
    Input --> Analyze["Analyze: learned task, complexity, sensitivity"] --> Plan["Plan: budget-aware graph"] --> Execute --> Verify
    Verify -->|Revise| Plan
    Verify -->|Accept or abstain| Result
    Execute --> Trace --> History --> Plan
~~~

## Results

On 235 natural-language requests with no command prefixes, learned analysis chose the correct route for 234. The original keyword rules chose correctly for 100. With learned analysis, 157 of 160 checkable outcomes were correct. Dynamic routing matched the always-run-everything pipeline with 19% fewer compute units. The chart has one point per analyzer and routing policy.

![Accuracy against compute units for each analyzer and policy](docs/natural-frontier.svg)

On the 102-case CPU suite with two local models, dynamic routing scored 99/102 against 92/102 for static routing, using 27 model calls against 42. [All benchmark results and limitations](docs/BENCHMARK_RESULTS.md)

## Run it

On Windows, run `start-demo.cmd`. On other platforms, use Python 3.10 or newer:

~~~sh
python -m pip install -e .
python -m neuroroute --discover --open
~~~

Try **What's 15% of 240?**, **is relay faster than atlas?** and **Which tier handles interactive requests?**. These run on tools and retrieval without model weights. General questions need a local model server; see the [demo guide](docs/DEMO_GUIDE.md).

## More

[Hackathon walkthrough](docs/HACKATHON_SUBMISSION.md) · [Architecture](docs/ARCHITECTURE.md) · [API](docs/API_SPECIFICATION.md) · [Deployment](docs/DEPLOYMENT.md) · [Known limitations](docs/KNOWN_LIMITATIONS.md) · [Decisions](docs/DECISION_LOG.md)

Development checks: `ruff check neuroroute tests benchmarks`, `mypy neuroroute`, `pytest -q`.
