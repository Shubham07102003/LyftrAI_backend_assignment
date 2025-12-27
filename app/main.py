import hashlib
import hmac
import json
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Any, Dict, Optional

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, PlainTextResponse
from pydantic import ValidationError

from .config import Settings, get_settings
from .logging_utils import RequestLoggerMiddleware, setup_logging
from .metrics import MetricsRegistry
from .models import WebhookMessage
from .storage import Database


def _ensure_ts_format(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    if not value.endswith("Z"):
        raise HTTPException(status_code=422, detail="since must end with Z")
    try:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="since must be ISO-8601") from exc
    return value


def _extract_message_id(body: bytes) -> Optional[str]:
    try:
        payload = json.loads(body.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None
    value = payload.get("message_id")
    if isinstance(value, str) and value.strip():
        return value
    return None


def _update_webhook_log_context(request: Request, **kwargs: Any) -> None:
    context = getattr(request.state, "log_context", {})
    context.update(kwargs)
    request.state.log_context = context


def create_app() -> FastAPI:
    settings = get_settings()
    database = Database(settings.database_url)
    metrics = MetricsRegistry()
    logger = setup_logging(settings.log_level)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        database.init_db()
        try:
            yield
        finally:
            database.close()

    app = FastAPI(lifespan=lifespan)
    app.add_middleware(RequestLoggerMiddleware, logger=logger, metrics=metrics)

    def get_db() -> Database:
        return database

    def get_metrics() -> MetricsRegistry:
        return metrics

    def get_app_settings() -> Settings:
        return settings

    async def verified_message(
        request: Request,
        registry: MetricsRegistry = Depends(get_metrics),
        app_settings: Settings = Depends(get_app_settings),
    ) -> WebhookMessage:
        secret = app_settings.webhook_secret
        if not secret:
            raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="WEBHOOK_SECRET not configured")

        raw_body = await request.body()
        signature = request.headers.get("X-Signature")
        expected = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
        if not signature or not hmac.compare_digest(signature, expected):
            message_id = _extract_message_id(raw_body)
            _update_webhook_log_context(
                request,
                message_id=message_id,
                dup=False,
                result="invalid_signature",
            )
            registry.inc_webhook_result("invalid_signature")
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid signature")

        try:
            payload = json.loads(raw_body.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            _update_webhook_log_context(request, dup=False, result="validation_error")
            registry.inc_webhook_result("validation_error")
            raise RequestValidationError(
                [
                    {
                        "loc": ("body",),
                        "msg": "Invalid JSON",
                        "type": "value_error.jsondecode",
                    }
                ]
            )

        try:
            message = WebhookMessage.model_validate(payload)
        except ValidationError as exc:
            _update_webhook_log_context(request, dup=False, result="validation_error")
            registry.inc_webhook_result("validation_error")
            raise RequestValidationError(exc.raw_errors)

        _update_webhook_log_context(request, message_id=message.message_id)
        return message

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(request: Request, exc: RequestValidationError):  # type: ignore[override]
        context = getattr(request.state, "log_context", {})
        if request.url.path == "/webhook" and "result" not in context:
            _update_webhook_log_context(request, result="validation_error", dup=False)
            metrics.inc_webhook_result("validation_error")
        return JSONResponse(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, content={"detail": exc.errors()})

    @app.get("/")
    async def root() -> Dict[str, str]:
        return {
            "message": "Lyftr AI backend ready. See /health/live, /health/ready, /webhook, /messages, /stats.",
            "docs": "/docs",
        }

    @app.get("/health/live")
    async def live() -> Dict[str, str]:
        return {"status": "ok"}

    @app.get("/health/ready")
    async def ready(db: Database = Depends(get_db), app_settings: Settings = Depends(get_app_settings)) -> Dict[str, str]:
        if not app_settings.webhook_secret:
            raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="WEBHOOK_SECRET not configured")
        if not db.is_ready():
            raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="database not ready")
        return {"status": "ready"}

    @app.get("/metrics")
    async def metrics_endpoint(registry: MetricsRegistry = Depends(get_metrics)) -> Response:
        return PlainTextResponse(registry.render(), media_type="text/plain")

    @app.post("/webhook")
    async def webhook(
        request: Request,
        message: WebhookMessage = Depends(verified_message),
        db: Database = Depends(get_db),
        registry: MetricsRegistry = Depends(get_metrics),
    ) -> Dict[str, str]:
        created = db.insert_message(
            message_id=message.message_id,
            from_msisdn=message.from_msisdn,
            to_msisdn=message.to_msisdn,
            ts=message.ts,
            text=message.text,
        )
        result = "created" if created else "duplicate"
        _update_webhook_log_context(
            request,
            message_id=message.message_id,
            dup=not created,
            result=result,
        )
        registry.inc_webhook_result(result)
        return {"status": "ok"}

    @app.get("/messages")
    async def list_messages(
        limit: int = Query(50, ge=1, le=100),
        offset: int = Query(0, ge=0),
        from_filter: Optional[str] = Query(None, alias="from"),
        since: Optional[str] = Query(None),
        q: Optional[str] = Query(None),
        db: Database = Depends(get_db),
    ) -> Dict[str, Any]:
        since_value = _ensure_ts_format(since)
        data, total = db.fetch_messages(limit, offset, from_filter, since_value, q)
        return {"data": data, "total": total, "limit": limit, "offset": offset}

    @app.get("/stats")
    async def stats(db: Database = Depends(get_db)) -> Dict[str, Any]:
        return db.stats()

    return app


app = create_app()
