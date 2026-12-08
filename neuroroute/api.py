"""Same-origin dashboard and bounded inference lifecycle API."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import secrets
import shutil
import sqlite3
import uuid
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Annotated, Literal, cast

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter
from starlette.exceptions import HTTPException as StarletteHTTPException

from .api_contracts import (
    AcceptedJob,
    ApiError,
    BenchmarkReport,
    ComponentResponse,
    Execution,
    GraphResponse,
    Health,
    IndexedDocument,
    Metrics,
    Readiness,
    TraceResponse,
)
from .calibration import Calibration
from .components import (
    Component,
    Corpus,
    Facts,
    Output,
    installed_ollama_models,
    registry,
    requested_modality,
)
from .embeddings import EmbeddingIndex
from .engine import Budget, Engine, Outcome
from .explain import explain
from .learning import learn_feedback, learn_routes
from .llama import installed_llama_models, llama
from .local_http import discover_json
from .media import (
    MAX_ATTACHMENT_B64,
    attachment_bytes,
    attachment_modality,
    media_answer,
    media_components,
    validate_attachment,
)
from .semantic import attach_verifier, load_classifier
from .storage import RETENTION_DAYS, Store, learn

MAX_BODY = 48_000
MAX_ACTIVE = 8
LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "[::1]", "testserver"})
LOGGER = logging.getLogger(__name__)


class Limits(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    timeout_ms: Annotated[int, Field(ge=10, le=30000)] = 8000
    units: Annotated[int, Field(ge=0, le=100)] = 32
    tokens: Annotated[int, Field(ge=0, le=16000)] = 2048
    models: Annotated[int, Field(ge=0, le=6)] = 3
    tools: Annotated[int, Field(ge=0, le=4)] = 2
    revisions: Annotated[int, Field(ge=0, le=4)] = 2


class InferenceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    text: str = Field(min_length=1, max_length=4000, pattern=r"\S")
    profile: Literal["auto", "speed", "balanced", "quality"] = "balanced"
    modality: Literal["text", "image", "audio", "vision"] = "text"
    budget: Limits = Limits()
    use_history: bool = True
    # Fixed baselines for side-by-side comparison with dynamic routing.
    policy: Literal["dynamic", "full", "strong"] = "dynamic"
    attachment_base64: str | None = Field(
        default=None, max_length=MAX_ATTACHMENT_B64, repr=False
    )


class Feedback(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    correct: bool


class Document(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    id: str = Field(min_length=1, max_length=48, pattern=r"^[a-zA-Z0-9_-]+$")
    text: str = Field(min_length=1, max_length=8000, pattern=r"\S")


@dataclass
class Job:
    events: list[Outcome] = field(default_factory=list)
    result: Outcome | None = None

    def snapshot(self, id: str) -> Outcome:
        if self.result is not None:
            return self.result
        return {
            "id": id,
            "status": "running",
            "graphs": [event for event in self.events if event["event"] == "graph"],
            "trace": self.events,
        }


def optional_port(name: str) -> int | None:
    value = os.getenv(name, "")
    if not value:
        return None
    if not value.isascii() or not value.isdecimal() or len(value) > 5:
        raise ValueError(f"{name} must be a loopback TCP port")
    port = int(value)
    if not 1024 <= port <= 65535:
        raise ValueError(f"{name} must be a loopback TCP port")
    return port


def visual_intent(text: str) -> bool:
    if re.search(r"\b(?:ocr|extract text|read text|transcribe)\b", text, re.IGNORECASE):
        return False
    return bool(
        re.search(
            r"\b(?:describe|analy[sz]e|identify|colou?r|objects?)\b",
            text,
            re.IGNORECASE,
        )
    )


def create_app(path: Path | None = None, token: str | None = None) -> FastAPI:
    database = (
        path
        if path is not None
        else Path(os.getenv("NEUROROUTE_DB", "neuroroute.sqlite"))
    )
    key = os.getenv("NEUROROUTE_API_TOKEN", "") if token is None else token
    allowed_hosts = LOCAL_HOSTS | {
        host.strip().lower()
        for host in os.getenv("NEUROROUTE_ALLOWED_HOSTS", "").split(",")
        if host.strip()
    }
    retention_days = int(os.getenv("NEUROROUTE_RETENTION_DAYS", "") or RETENTION_DAYS)
    if retention_days < 1:
        raise ValueError("NEUROROUTE_RETENTION_DAYS must be a positive number of days")
    jobs: dict[str, Job] = {}
    active: dict[str, asyncio.Task[None]] = {}
    corpus_dir = os.getenv("NEUROROUTE_CORPUS_DIR", "").strip()
    corpus = Corpus.from_directory(Path(corpus_dir)) if corpus_dir else Corpus()
    log_format = os.getenv("NEUROROUTE_LOG_FORMAT", "text").lower()
    if log_format not in ("text", "json"):
        raise ValueError("NEUROROUTE_LOG_FORMAT must be text or json")

    def log_event(level: int, event: str, **fields: object) -> None:
        if log_format == "json":
            LOGGER.log(
                level, json.dumps({"event": event, **fields}, separators=(",", ":"))
            )
        else:
            LOGGER.log(
                level,
                "%s %s",
                event,
                " ".join(f"{key}={value}" for key, value in fields.items()),
            )

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.store = Store(database, retention_days)
        corpus_ports = tuple(
            int(port)
            for port in os.getenv("NEUROROUTE_LLAMA_PORTS", "").split(",")
            if port
        )
        if any(port < 1024 or port > 65535 for port in corpus_ports):
            raise ValueError("Invalid llama.cpp loopback port")
        requested = tuple(
            dict.fromkeys(
                name.strip()
                for name in os.getenv("NEUROROUTE_OLLAMA_MODELS", "").split(",")
                if name.strip()
            )
        )[:3]
        available = installed_ollama_models() if requested else set()
        models = tuple(name for name in requested if name in available)
        discovered = installed_llama_models(corpus_ports)
        providers = tuple(llama(port, model) for port, model in discovered)
        available_components = registry(
            corpus,
            models,
            providers,
            provider_names=tuple(
                Path(model.replace("\\", "/")).name for _, model in discovered
            ),
        )
        embed_port = optional_port("NEUROROUTE_EMBED_PORT")
        if embed_port is not None:
            for port, model in installed_llama_models((embed_port,)):
                index = EmbeddingIndex(corpus, port, model)
                available_components["retrieve-neural"] = Component(
                    "retrieve-neural",
                    (),
                    "evidence",
                    index.retrieve,
                    0.99,
                    450,
                    4,
                    timeout=12,
                    retrieval_index="neural",
                )
        command = os.getenv("NEUROROUTE_OCR_COMMAND")
        whisper_port = optional_port("NEUROROUTE_WHISPER_PORT")
        available_components.update(
            media_components(
                shutil.which(command) if command else None,
                whisper_port,
            )
        )
        vision_port = optional_port("NEUROROUTE_VISION_PORT")
        if vision_port is not None:
            for port, model in installed_llama_models((vision_port,)):
                available_components["vision-model"] = Component(
                    "vision-model",
                    (),
                    "vision",
                    llama(port, model, 96, vision=True),
                    0.8,
                    3000,
                    8,
                    "model",
                    29,
                    ("vision",),
                    model_name=Path(model.replace("\\", "/")).name,
                )
                available_components["vision-answer"] = Component(
                    "vision-answer",
                    ("vision",),
                    "answer",
                    media_answer,
                    0.83,
                    modalities=("vision",),
                )
        nli_path = os.getenv("NEUROROUTE_NLI_DIR")
        if nli_path:
            attach_verifier(available_components, load_classifier(Path(nli_path)))
        calibration = None
        artifact = os.getenv("NEUROROUTE_CALIBRATION_FILE")
        if artifact:
            try:
                calibration = Calibration.load_many(Path(artifact))
            except (OSError, TypeError, ValueError, KeyError):
                log_event(logging.WARNING, "calibration_load_failed")
        app.state.engine = Engine(
            available_components,
            app.state.store.history(),
            calibration,
            app.state.store.routing(),
        )
        app.state.demo_ports = (
            tuple(port for port, _ in discovered),
            vision_port,
            whisper_port,
        )
        app.state.demo_ollama = models
        yield
        tasks = tuple(active.values())
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    app = FastAPI(title="NeuroRoute", version="0.1.0", lifespan=lifespan)

    @app.middleware("http")
    async def protect(request: Request, call_next):
        # Without a token, only local names may reach the service. This stops a
        # web page from reaching it through a rebound DNS name.
        host = request.headers.get("host", "").lower()
        if not key and re.sub(r":\d+$", "", host) not in allowed_hosts:
            return JSONResponse({"error": "host_not_allowed"}, status_code=421)
        if request.url.path.startswith("/v1/"):
            presented = request.headers.get("authorization", "").encode()
            if key and not secrets.compare_digest(presented, f"Bearer {key}".encode()):
                return JSONResponse({"error": "unauthorized"}, status_code=401)
        if request.method == "POST":
            length = request.headers.get("content-length")
            if (
                request.headers.get("transfer-encoding")
                or length is None
                or not length.isascii()
                or not length.isdecimal()
            ):
                return JSONResponse(
                    {"error": "content_length_required"}, status_code=411
                )
            limit = (
                MAX_BODY + MAX_ATTACHMENT_B64
                if request.url.path == "/v1/inference"
                else MAX_BODY
            )
            if len(length) > 8 or int(length) > limit:
                return JSONResponse({"error": "body_too_large"}, status_code=413)
        response: Response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, exc: RequestValidationError):
        return JSONResponse(
            {
                "error": "invalid_request",
                "fields": [list(item["loc"]) for item in exc.errors()],
            },
            status_code=422,
        )

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException):
        return JSONResponse(
            {"error": exc.detail}, status_code=exc.status_code, headers=exc.headers
        )

    def get(id: str) -> Outcome:
        if id in jobs:
            return jobs[id].snapshot(id)
        snapshot = cast(Store, app.state.store).get(id)
        if snapshot is None:
            raise HTTPException(404, "unknown_execution")
        return snapshot

    async def run(
        id: str,
        job: Job,
        body: InferenceRequest,
        modality: str,
        attachment: bytes | None,
    ) -> None:
        try:
            engine = cast(Engine, app.state.engine)
            limits = body.budget.model_dump()
            if "timeout_ms" not in body.budget.model_fields_set:
                limits["timeout_ms"] = engine.time_limit(body.text, modality)
            result = await engine.infer(
                body.text,
                body.profile,
                Budget(**limits),
                modality,
                job.events.append,
                id,
                body.policy,
                attachment,
                use_history=body.use_history,
            )
            result["explanation"] = explain(result, engine.registry, body.text)
            # Baseline runs must not teach the dynamic router.
            teaches = body.use_history and body.policy == "dynamic"
            learned = learn(result, engine.history) if teaches else {}
            routes = learn_routes(result, engine.learned) if teaches else {}
            try:
                await asyncio.to_thread(
                    cast(Store, app.state.store).save, result, learned, routes
                )
            except sqlite3.Error as exc:
                # Keep the answer; only its record is lost.
                log_event(
                    logging.WARNING,
                    "execution_not_saved",
                    id=id,
                    error_type=type(exc).__name__,
                )
            job.result = result
            log_event(
                logging.INFO,
                "execution_finished",
                id=id,
                status=result["status"],
                reason=result["reason"],
            )
        except Exception as exc:  # noqa: BLE001 - finalize jobs without logging request data.
            log_event(
                logging.ERROR, "execution_failed", id=id, error_type=type(exc).__name__
            )
            job.result = {
                "id": id,
                "status": "failed",
                "reason": "execution_error",
                "trace": job.events,
                "graphs": [],
            }
        finally:
            active.pop(id, None)
            for stale in list(jobs)[:-32]:
                if stale not in active:
                    del jobs[stale]

    @app.get("/", include_in_schema=False)
    async def dashboard():
        return FileResponse(Path(__file__).with_name("dashboard.html"))

    @app.get("/v1/demo/replay", include_in_schema=False)
    async def demo_replay():
        return FileResponse(
            Path(__file__).with_name("demo_replay.json"), media_type="application/json"
        )

    @app.get("/v1/demo/status", include_in_schema=False)
    async def demo_status():
        text_ports, vision_port, whisper_port = app.state.demo_ports
        components = cast(Engine, app.state.engine).registry

        def audio_up() -> bool:
            if whisper_port is None:
                return False
            try:
                return discover_json(whisper_port, "/health").get("status") == "ok"
            except (OSError, TypeError, ValueError):
                return False

        text, vision, audio, ollama = await asyncio.gather(
            asyncio.to_thread(installed_llama_models, text_ports),
            asyncio.to_thread(
                installed_llama_models,
                (vision_port,) if vision_port and "vision-model" in components else (),
            ),
            asyncio.to_thread(audio_up),
            asyncio.to_thread(installed_ollama_models)
            if app.state.demo_ollama
            else asyncio.sleep(0, result=set()),
        )

        def state(registered: bool, online: bool) -> str:
            return "ready" if online else "offline" if registered else "setup_required"

        return {
            "text": state(
                bool(text_ports or app.state.demo_ollama),
                bool(text or set(app.state.demo_ollama) & ollama),
            ),
            "vision": state("vision-model" in components, bool(vision)),
            "ocr": "ready" if "ocr-png" in components else "setup_required",
            "audio": state(whisper_port is not None, audio),
            "replay": True,
        }

    @app.get("/health", response_model=Health)
    async def health():
        return {"status": "ok"}

    @app.get("/ready", response_model=Readiness)
    async def ready():
        return {"status": "ready", "components": len(app.state.engine.registry)}

    @app.post(
        "/v1/inference",
        response_model=Execution,
        response_model_exclude_unset=True,
        responses={
            202: {
                "model": AcceptedJob,
                "headers": {"Location": {"schema": {"type": "string"}}},
            },
            401: {"model": ApiError},
            411: {"model": ApiError},
            413: {"model": ApiError},
            422: {"model": ApiError},
            429: {"model": ApiError},
        },
    )
    async def inference(body: InferenceRequest, request: Request):
        if len(active) >= MAX_ACTIVE:
            raise HTTPException(429, "execution_capacity_reached")
        explicit = "modality" in body.model_fields_set
        modality = body.modality if explicit else requested_modality(body.text)
        attachment = None
        try:
            if body.attachment_base64 is not None:
                data = attachment_bytes(body.attachment_base64)
                if not explicit and modality == "text":
                    modality = attachment_modality(data)
                if modality == "image" and visual_intent(body.text):
                    modality = "vision"
                attachment = validate_attachment(modality, data)
        except ValueError as exc:
            raise HTTPException(422, "invalid_attachment") from exc
        id = uuid.uuid4().hex
        job = jobs[id] = Job()
        active[id] = asyncio.create_task(run(id, job, body, modality, attachment))
        if "respond-async" in request.headers.get("prefer", "").lower():
            return JSONResponse(
                {"id": id, "status": "running"},
                status_code=202,
                headers={"Location": f"/v1/executions/{id}"},
            )
        await asyncio.shield(active[id])
        return job.snapshot(id)

    @app.get(
        "/v1/executions/{id}",
        response_model=Execution,
        response_model_exclude_unset=True,
        responses={401: {"model": ApiError}, 404: {"model": ApiError}},
    )
    async def execution(id: str):
        return get(id)

    @app.post(
        "/v1/executions/{id}/feedback",
        status_code=204,
        responses={
            401: {"model": ApiError},
            404: {"model": ApiError},
            409: {"model": ApiError},
        },
    )
    async def feedback(id: str, body: Feedback) -> None:
        store = cast(Store, app.state.store)
        saved = store.get(id)
        if saved is None:
            raise HTTPException(404, "unknown_execution")
        trace = cast(list[Outcome], saved["trace"])
        if saved["status"] != "accepted" or any(
            event["event"] == "feedback" for event in trace
        ):
            raise HTTPException(409, "feedback_not_accepted")
        trace.append({"event": "feedback", "correct": body.correct})
        routes = learn_feedback(saved, body.correct, app.state.engine.learned)
        store.save_feedback(saved, routes)

    @app.get(
        "/v1/executions/{id}/graph",
        response_model=GraphResponse,
        response_model_exclude_unset=True,
        responses={401: {"model": ApiError}, 404: {"model": ApiError}},
    )
    async def graph(id: str):
        return {"id": id, "graphs": get(id)["graphs"]}

    @app.get(
        "/v1/executions/{id}/trace",
        response_model=TraceResponse,
        response_model_exclude_unset=True,
        responses={401: {"model": ApiError}, 404: {"model": ApiError}},
    )
    async def trace(id: str):
        return {"id": id, "trace": get(id)["trace"]}

    @app.get(
        "/v1/components",
        response_model=list[ComponentResponse],
        responses={401: {"model": ApiError}},
    )
    async def components():
        engine = cast(Engine, app.state.engine)
        return [
            {
                "id": item.id,
                "inputs": item.inputs,
                "output": item.output,
                "latency_ms": item.latency_ms,
                "units": item.units,
                "family": item.family,
                "model_name": item.model_name,
                "timeout_seconds": item.timeout,
                "modalities": item.modalities,
                "capabilities": [item.output],
                "availability": "registered",
                "health": engine.health.snapshot(item.provider)
                if item.family == "model"
                else None,
                "availability_basis": "startup_configuration_and_discovery",
                "estimated_api_cost_usd": 0.0,
                "usd_per_1k_tokens": item.usd_per_1k_tokens,
                "resource_requirements": {
                    "compute_units": item.units,
                    "model_calls": int(item.family == "model"),
                    "tool_calls": int(item.family == "tool"),
                    "gpu_required": False,
                    "memory_bytes": None,
                },
                "input_schema": {
                    "request": TypeAdapter(Facts).json_schema(),
                    "dependency_kinds": list(item.inputs),
                },
                "output_schema": TypeAdapter(Output).json_schema(),
                "reliability_history": [
                    {
                        "task": task,
                        "latency_ms": latency,
                        "operational_success": reliability,
                    }
                    for (task, component), (latency, reliability) in sorted(
                        engine.history.items()
                    )
                    if component == item.id
                ],
            }
            for item in engine.registry.values()
        ]

    @app.get(
        "/v1/metrics", response_model=Metrics, responses={401: {"model": ApiError}}
    )
    async def metrics():
        rows = cast(Store, app.state.store).recent()
        usages = [cast(dict[str, float], row["usage"]) for row in rows]
        verification = [cast(Outcome, row["verification"]) for row in rows]
        scores = [
            cast(float, item["confidence"])
            for item in verification
            if item.get("confidence") is not None
        ]
        return {
            "sample": len(rows),
            "accepted": sum(row["status"] == "accepted" for row in rows),
            "replanned": sum(len(cast(list, row["graphs"])) > 1 for row in rows),
            "verified": sum(item.get("status") == "passed" for item in verification),
            "verification_attempted": sum(
                item.get("status") in ("passed", "failed") for item in verification
            ),
            "mean_confidence": sum(scores) / len(scores) if scores else None,
            "mean_usage": {
                key: sum(usage[key] for usage in usages) / len(usages)
                for key in usages[0]
            }
            if usages
            else {},
        }

    @app.get(
        "/v1/benchmark",
        response_model=BenchmarkReport | None,
        responses={401: {"model": ApiError}},
    )
    async def benchmark():
        file = Path(__file__).with_name("benchmark_summary.json")
        return json.loads(file.read_text(encoding="utf-8")) if file.exists() else None

    @app.post(
        "/v1/documents",
        status_code=201,
        response_model=IndexedDocument,
        responses={code: {"model": ApiError} for code in (401, 409, 411, 413, 422)},
    )
    async def ingest(doc: Document):
        try:
            corpus.add(doc.id, doc.text)
        except ValueError as exc:
            raise HTTPException(409, "corpus_full") from exc
        return {"id": doc.id, "status": "indexed"}

    return app


app = create_app()
