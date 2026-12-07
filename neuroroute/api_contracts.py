"""Public response models for the inference lifecycle."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, JsonValue


class AcceptedJob(BaseModel):
    id: str
    status: Literal["running"]


class GraphNode(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    id: str
    parents: tuple[str, ...]
    model_name: str | None = None


class GraphRevision(BaseModel):
    event: Literal["graph"]
    revision: int
    utility: float
    nodes: list[GraphNode]
    rationale: dict[str, str | int | float] | None = None


class GraphResponse(BaseModel):
    id: str
    graphs: list[GraphRevision]


class TraceEvent(BaseModel):
    model_config = ConfigDict(extra="allow", protected_namespaces=())
    event: str
    status: str | None = None
    reason: str | None = None
    component: str | None = None
    elapsed_ms: float | None = None
    revision: int | None = None
    attempt_elapsed_ms: float | None = None
    model_calls: int | None = None


class TraceResponse(BaseModel):
    id: str
    trace: list[TraceEvent]


class Usage(BaseModel):
    units: int
    models: int
    tools: int
    tokens: int
    elapsed_ms: float
    estimated_api_cost_usd: float


class Verification(BaseModel):
    status: (
        Literal["passed", "failed", "skipped", "unverified", "inconclusive"] | None
    ) = None
    event: Literal["verification"] | None = None
    confidence: float | None = None
    checks: list[str] | None = None
    next_action: str | None = None
    method: str | None = None
    sources: tuple[str, ...] | None = None
    calibrated_probability: float | None = None
    expected_correctness: float | None = None
    semantic_entailment: float | None = None
    calibrated_entailment_probability: float | None = None


class Routing(BaseModel):
    method: Literal["rule", "learned"]
    confidence: float | None = None


class Execution(GraphResponse, TraceResponse):
    status: Literal["running", "accepted", "abstained", "unsupported", "failed"]
    task: str | None = None
    domain: str | None = None
    modality: str | None = None
    complexity: float | None = None
    routing: Routing | None = None
    reason: str | None = None
    answer: str | None = None
    sources: tuple[str, ...] | None = None
    usage: Usage | None = None
    verification: Verification | None = None
    planning_ms: float | None = None
    budget: dict[str, int] | None = None
    policy: str | None = None
    explanation: list[str] | None = None


class Metrics(BaseModel):
    sample: int
    accepted: int
    replanned: int
    verified: int
    verification_attempted: int
    mean_confidence: float | None
    mean_usage: dict[str, float]


class ApiError(BaseModel):
    error: str
    fields: list[list[str | int]] | None = None


class Health(BaseModel):
    status: Literal["ok"]


class Readiness(BaseModel):
    status: Literal["ready"]
    components: int


class IndexedDocument(BaseModel):
    id: str
    status: Literal["indexed"]


class Resources(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    compute_units: int
    model_calls: int
    tool_calls: int
    gpu_required: bool
    memory_bytes: int | None


class Observation(BaseModel):
    task: str
    latency_ms: float
    operational_success: float


class ProviderState(BaseModel):
    """Runtime state of a model provider, unlike startup discovery."""

    state: Literal["closed", "open", "half_open"]
    eligible: bool
    calls: int
    failures: int
    consecutive_failures: int
    recent_latency_ms: float | None
    last_failure: str | None
    retry_in_seconds: float | None
    recovered_seconds_ago: float | None


class ComponentResponse(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    id: str
    inputs: tuple[str, ...]
    output: str
    latency_ms: float
    units: int
    family: str
    model_name: str | None = None
    timeout_seconds: float
    modalities: tuple[str, ...]
    capabilities: list[str]
    availability: str
    availability_basis: str
    health: ProviderState | None = None
    estimated_api_cost_usd: float
    usd_per_1k_tokens: float = 0.0
    resource_requirements: Resources
    input_schema: dict[str, JsonValue]
    output_schema: dict[str, JsonValue]
    reliability_history: list[Observation]


class BenchmarkPolicy(BaseModel):
    model_config = ConfigDict(extra="allow")
    n: int
    success_rate: float
    mean_ms: float
    p95_ms: float
    mean_tokens: float
    replans: int


class BenchmarkReport(BaseModel):
    model_config = ConfigDict(extra="allow")
    label: str
    policies: dict[str, BenchmarkPolicy]
