# Security
Bind to loopback by default. Require token authorization for externally reachable API deployments. Limit JSON bodies, wait time and concurrent execution. Treat documents and model text as untrusted. Tools receive bounded typed arguments and have no shell, URL, or filesystem capability. Never persist raw prompts, model outputs or secrets to execution traces.
