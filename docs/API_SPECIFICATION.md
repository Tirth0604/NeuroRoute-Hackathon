# API specification
Provide POST /v1/inference, GET /v1/executions/{id}, graph and trace subresources, GET /v1/components and /v1/metrics, POST /v1/documents, and /health and /ready. The initial contract accepts text, profile, modality and budget. Execution updates can use event snapshots polled by an ID allocated before completion.
