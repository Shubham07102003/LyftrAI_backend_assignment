import json
import logging
import sys
from datetime import datetime, timezone
from time import perf_counter
from typing import Any, Dict, Optional
from uuid import uuid4

from fastapi import HTTPException
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

from .metrics import MetricsRegistry


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def setup_logging(level: str) -> logging.Logger:
    logger = logging.getLogger("app")
    if not logger.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(logging.Formatter("%(message)s"))
        logger.addHandler(handler)
    logger.propagate = False
    logger.setLevel(level)
    return logger


def _base_log_record(request: Request, request_id: str, status_code: int, latency_ms: float) -> Dict[str, Any]:
    return {
        "ts": utc_now_iso(),
        "level": "INFO",
        "request_id": request_id,
        "method": request.method,
        "path": request.url.path,
        "status": status_code,
        "latency_ms": round(latency_ms, 3),
    }


class RequestLoggerMiddleware(BaseHTTPMiddleware):
    def __init__(self, app, logger: logging.Logger, metrics: MetricsRegistry):  # type: ignore[no-untyped-def]
        super().__init__(app)
        self._logger = logger
        self._metrics = metrics

    async def dispatch(self, request: Request, call_next):  # type: ignore[override]
        request_id = str(uuid4())
        request.state.request_id = request_id
        request.state.log_context = getattr(request.state, "log_context", {})
        start = perf_counter()
        response: Optional[Response] = None
        status_code = 500
        try:
            response = await call_next(request)
            status_code = response.status_code
            return response
        except HTTPException as exc:
            status_code = exc.status_code
            raise
        except Exception:
            status_code = 500
            raise
        finally:
            latency_ms = (perf_counter() - start) * 1000
            record = _base_log_record(request, request_id, status_code, latency_ms)
            extra: Dict[str, Any] = getattr(request.state, "log_context", {})
            if extra:
                record.update(extra)
            self._logger.info(json.dumps(record))
            self._metrics.inc_http_request(request.url.path, status_code)
            self._metrics.observe_latency(request.url.path, status_code, latency_ms)
