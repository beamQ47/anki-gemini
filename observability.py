"""Observability: structured logging, metrics, request tracing."""

import hmac
import os
import time
import uuid
from contextvars import ContextVar
from typing import Any

import structlog
from fastapi import Request, Response
from prometheus_client import Counter, Gauge, Histogram, generate_latest
from starlette.middleware.base import BaseHTTPMiddleware

# Context variable for request ID (accessible anywhere during request)
request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)
user_id_var: ContextVar[str | None] = ContextVar("user_id", default=None)


def get_request_id() -> str | None:
    """Get current request ID from context."""
    return request_id_var.get()


def get_user_id() -> str | None:
    """Get current user ID from context."""
    return user_id_var.get()


# --- Structured Logging Setup ---

def setup_logging() -> None:
    """Configure structlog for JSON output."""
    log_level = os.getenv("LOG_LEVEL", "INFO").upper()

    structlog.configure(
        wrapper_class=structlog.make_filtering_bound_logger(log_level),
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            structlog.processors.JSONRenderer(),
        ],
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=True,
    )


def get_logger(name: str) -> structlog.stdlib.BoundLogger:
    """Get a structured logger instance."""
    return structlog.get_logger(name)  # type: ignore[no-any-return]


# --- Prometheus Metrics ---

# HTTP metrics
http_requests_total = Counter(
    "http_requests_total",
    "Total HTTP requests",
    ["method", "endpoint", "status_code"],
)

http_request_duration_seconds = Histogram(
    "http_request_duration_seconds",
    "HTTP request latency in seconds",
    ["method", "endpoint"],
    buckets=[0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0],
)

# Business metrics
generation_requests_total = Counter(
    "generation_requests_total",
    "Total card generation requests",
    ["user_id", "model", "status"],  # status: success, error, cancelled
)

generation_latency_seconds = Histogram(
    "generation_latency_seconds",
    "Card generation latency in seconds",
    ["model"],
    buckets=[0.5, 1.0, 2.0, 5.0, 10.0, 30.0, 60.0, 120.0],
)

gemini_tokens_total = Counter(
    "gemini_tokens_total",
    "Total Gemini tokens used",
    ["model", "type"],  # type_values: input, output
)

active_generations = Gauge(
    "active_generations",
    "Number of currently active generation tasks",
)

deck_operations_total = Counter(
    "deck_operations_total",
    "Total deck CRUD operations",
    ["operation", "status"],  # operation_values: create, read, update, delete, export
)

note_operations_total = Counter(
    "note_operations_total",
    "Total note/card CRUD operations",
    ["operation", "status"],
)

auth_operations_total = Counter(
    "auth_operations_total",
    "Total authentication operations",
    ["operation", "status"],  # operation_values: verify, refresh, cache_hit, cache_miss
)

db_pool_connections = Gauge(
    "db_pool_connections",
    "Current database pool connections",
    ["state"],  # state_values: idle, used
)

# --- Middleware ---

class RequestIDMiddleware(BaseHTTPMiddleware):
    """Add request ID to each request for tracing."""

    async def dispatch(self, request: Request, call_next: Any) -> Response:
        request_id = request.headers.get("X-Request-ID", str(uuid.uuid4())[:8])
        request_id_var.set(request_id)

        # Add to response headers for client-side correlation
        response: Response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        return response


class MetricsMiddleware(BaseHTTPMiddleware):
    """Collect HTTP metrics."""

    async def dispatch(self, request: Request, call_next: Any) -> Response:
        # Skip metrics endpoint itself
        if request.url.path == "/metrics":
            return await call_next(request)  # type: ignore[no-any-return]

        start_time = time.time()
        method = request.method
        path = request.url.path

        # Normalize path for cardinality control
        endpoint = _normalize_path(path)

        response: Response = await call_next(request)

        duration = time.time() - start_time
        status_code = response.status_code

        http_requests_total.labels(
            method=method, endpoint=endpoint, status_code=str(status_code)
        ).inc()
        http_request_duration_seconds.labels(
            method=method, endpoint=endpoint
        ).observe(duration)

        return response


def _normalize_path(path: str) -> str:
    """Normalize path to limit cardinality."""
    # Replace UUIDs with placeholder
    import re
    path = re.sub(r"/[0-9a-f-]{36}", "/:id", path, flags=re.IGNORECASE)
    path = re.sub(r"/[0-9a-f-]{8}", "/:id", path, flags=re.IGNORECASE)
    return path


class LoggingMiddleware(BaseHTTPMiddleware):
    """Structured request/response logging."""

    def __init__(self, app: Any) -> None:
        super().__init__(app)
        self.logger = get_logger("http")

    async def dispatch(self, request: Request, call_next: Any) -> Response:
        if request.url.path in ("/api/health", "/health"):
            return await call_next(request)  # type: ignore[no-any-return]

        request_id = get_request_id() or "unknown"
        user_id = get_user_id()
        start_time = time.time()

        self.logger.info(
            "request_started",
            request_id=request_id,
            user_id=user_id,
            method=request.method,
            path=request.url.path,
            query_params=dict(request.query_params),
            client_ip=request.client.host if request.client else None,
        )

        try:
            response: Response = await call_next(request)
        except Exception as e:
            duration = time.time() - start_time
            self.logger.exception(
                "request_failed",
                request_id=request_id,
                user_id=user_id,
                method=request.method,
                path=request.url.path,
                duration_ms=round(duration * 1000),
                error=str(e),
            )
            raise

        duration = time.time() - start_time
        self.logger.info(
            "request_completed",
            request_id=request_id,
            user_id=user_id,
            method=request.method,
            path=request.url.path,
            status_code=response.status_code,
            duration_ms=round(duration * 1000),
        )
        return response


# --- Metrics Endpoint ---

def metrics_response(request: Request) -> Response:
    """Prometheus /metrics endpoint (захищений METRICS_TOKEN)."""
    expected = (os.getenv("METRICS_TOKEN") or "").strip()
    if not expected:
        return Response(status_code=404)

    provided = (request.headers.get("X-Metrics-Token") or "").strip()
    if not provided:
        auth_header = (request.headers.get("Authorization") or "").strip()
        scheme, _, token = auth_header.partition(" ")
        if scheme.lower() == "bearer":
            provided = token.strip()

    if not provided or not hmac.compare_digest(provided, expected):
        return Response(status_code=403)

    return Response(
        content=generate_latest(),
        media_type="text/plain; version=0.0.4; charset=utf-8",
    )


# --- Helper Functions for Business Metrics ---

def record_generation_request(user_id: str, model: str, status: str) -> None:
    """Record a generation request."""
    generation_requests_total.labels(
        user_id=user_id[:8], model=model, status=status
    ).inc()


def record_generation_latency(model: str, latency_seconds: float) -> None:
    """Record generation latency."""
    generation_latency_seconds.labels(model=model).observe(latency_seconds)


def record_gemini_tokens(model: str, input_tokens: int, output_tokens: int) -> None:
    """Record Gemini token usage."""
    if input_tokens > 0:
        gemini_tokens_total.labels(model=model, type="input").inc(input_tokens)
    if output_tokens > 0:
        gemini_tokens_total.labels(model=model, type="output").inc(output_tokens)


def set_active_generations(count: int) -> None:
    """Set active generations gauge."""
    active_generations.set(count)


def record_deck_operation(operation: str, status: str) -> None:
    """Record deck CRUD operation."""
    deck_operations_total.labels(operation=operation, status=status).inc()


def record_note_operation(operation: str, status: str) -> None:
    """Record note/card CRUD operation."""
    note_operations_total.labels(operation=operation, status=status).inc()


def record_auth_operation(operation: str, status: str) -> None:
    """Record auth operation."""
    auth_operations_total.labels(operation=operation, status=status).inc()


def update_db_pool_metrics(idle: int, used: int) -> None:
    """Update database pool metrics."""
    db_pool_connections.labels(state="idle").set(idle)
    db_pool_connections.labels(state="used").set(used)
