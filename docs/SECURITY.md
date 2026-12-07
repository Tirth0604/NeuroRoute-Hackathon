# Security
Bind to loopback by default. Require token authorization for externally reachable API deployments. Limit JSON bodies, wait time and concurrent execution. Treat documents and model text as untrusted. Tools receive bounded typed arguments and have no shell, URL, or filesystem capability. Never persist raw prompts, model outputs or secrets to execution traces.

The model may propose a calculator or catalog lookup through a minimal JSON marker. The engine independently derives the argument from a narrow original-request pattern and builds a new authorized graph. Unsupported tools, extra proposal fields, invalid original arguments and exhausted budgets terminate without invoking a tool. The proposal and original arguments stay out of the trace.

GitHub Actions runs a failing dependency advisory check using pip-audit against the resolved application environment, including its optional NLI packages. This check covers published advisories for the installed Python package versions. Runtime binaries and model artifacts have their own release and provenance checks.

Use `NEUROROUTE_LOG_FORMAT=json` to emit JSON execution events through the application logger. The default is `text`. Both formats record execution IDs and bounded status, reason or error type. Prompt text, generated answers, attachments and authorization data are excluded. The host controls logger level and formatting.

Without an API token the service answers only requests addressed to localhost names, which blocks DNS rebinding from a web page. Add other names with `NEUROROUTE_ALLOWED_HOSTS` (comma-separated). Run metadata is deleted after `NEUROROUTE_RETENTION_DAYS` (default 30) or beyond 10,000 runs.
