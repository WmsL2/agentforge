# ruff: noqa: I001 - Imports structured for Jinja2 template conditionals
"""FastAPI application entry point."""

import asyncio
import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import TypedDict

from fastapi import FastAPI
from fastapi_pagination import add_pagination
from starlette.middleware.cors import CORSMiddleware
from starlette.types import ASGIApp

from app import __version__
from app.api.exception_handlers import register_exception_handlers
from app.api.router import api_router
from app.composition.tool_platform import open_tool_platform
from app.core.config import settings
from app.db.session import close_db
from app.core.logging import setup_api_logging
from app.core.middleware import (
    RequestIDMiddleware,
    SecurityHeadersMiddleware,
    UploadBodyLimitMiddleware,
)
from app.core.metrics import OperationalMetrics
from app.clients.redis import RedisClient
from app.services.tool import ToolRegistry

logger = logging.getLogger(__name__)


class LifespanState(TypedDict, total=False):
    """Lifespan state - resources available via request.state."""

    redis: RedisClient
    tool_registry: ToolRegistry


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[LifespanState, None]:
    """Application lifespan - startup and shutdown events.

    Resources yielded here are available via request.state in route handlers.
    See: https://asgi.readthedocs.io/en/latest/specs/lifespan.html#lifespan-state
    """
    state: LifespanState = {}
    redis_client = None
    body_error: BaseException | None = None
    primary: BaseException | None = None
    try:
        redis_client = RedisClient()
        await redis_client.connect()
        state["redis"] = redis_client
        async with open_tool_platform(settings.MCP_STDIO_SERVERS) as tool_registry:
            state["tool_registry"] = tool_registry
            try:
                yield state
            except BaseException as error:
                body_error = error
                raise
    except BaseException as error:
        primary = body_error if body_error is not None else error
        if primary is not error:
            logger.error("API_TOOL_PLATFORM_CLEANUP_FAILED")
            raise primary from None
        raise
    finally:
        cleanup_error: BaseException | None = None
        if redis_client is not None:
            try:
                await redis_client.close()
            except BaseException as error:
                cleanup_error = error
                logger.error("API_REDIS_CLOSE_FAILED")
        try:
            await close_db()
        except BaseException as error:
            if cleanup_error is None or isinstance(error, asyncio.CancelledError):
                cleanup_error = error
            logger.error("API_DB_DISPOSE_FAILED")
        if primary is None and cleanup_error is not None:
            raise cleanup_error


SHOW_DOCS_ENVIRONMENTS = ("local", "staging", "development")


class ObservedFastAPI(FastAPI):
    """Observe outside ServerErrorMiddleware, including generated HTTP 500 bodies."""

    def build_middleware_stack(self) -> ASGIApp:
        return RequestIDMiddleware(
            super().build_middleware_stack(),
            self.state.operational_metrics,
            metrics_path=f"{settings.API_V1_STR}/metrics",
        )


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    show_docs = settings.ENVIRONMENT in SHOW_DOCS_ENVIRONMENTS
    openapi_url = f"{settings.API_V1_STR}/openapi.json" if show_docs else None
    docs_url = "/docs" if show_docs else None
    redoc_url = "/redoc" if show_docs else None

    openapi_tags = [
        {
            "name": "health",
            "description": "Health check endpoints for monitoring and Kubernetes probes",
        },
        {
            "name": "auth",
            "description": "Authentication endpoints - login, register, token refresh",
        },
        {
            "name": "users",
            "description": "User management endpoints",
        },
        {
            "name": "sessions",
            "description": "Session management - view and manage active login sessions",
        },
        {
            "name": "conversations",
            "description": "AI conversation persistence - manage chat history",
        },
        {
            "name": "agent",
            "description": "AI agent WebSocket endpoint for real-time chat",
        },
        {
            "name": "workflows",
            "description": "Durable workflow execution, checkpoints, human approval, and execution observability",
        },
        {
            "name": "workspaces",
            "description": "Workspace membership and RBAC management",
        },
        {
            "name": "knowledge-bases",
            "description": "Workspace-scoped knowledge base management",
        },
        {
            "name": "knowledge-documents",
            "description": "Private document upload, parsing, and retrieval",
        },
    ]

    setup_api_logging()

    app = ObservedFastAPI(
        title=settings.PROJECT_NAME,
        summary="FastAPI application",
        description="""
Enterprise Agent Workflow Platform

## Features
- **Authentication**: JWT-based authentication with refresh tokens
- **API Key**: Header-based API key authentication
- **Database**: Async database operations
- **Redis**: Caching and session storage
- **Rate Limiting**: Request rate limiting per client
- **Workflow Core**: definitions, DAG validation, durable execution, checkpoints, human approval, and RunStep / Trace execution observability
- **Agent Runtime & Tool Platform**: Agent execution, native tools, and MCP integration
- **Workspace & RBAC**: Workspace membership and role-derived authorization

## Documentation

- [Swagger UI](/docs) - Interactive API documentation
- [ReDoc](/redoc) - Alternative documentation view
        """.strip(),
        version=__version__,
        openapi_url=openapi_url,
        docs_url=docs_url,
        redoc_url=redoc_url,
        openapi_tags=openapi_tags,
        contact={
            "name": "WHLiu",
            "email": "wenhaoliu03@163.com",
        },
        license_info={
            "name": "MIT",
            "identifier": "MIT",
        },
        lifespan=lifespan,
    )

    app.state.operational_metrics = OperationalMetrics()

    register_exception_handlers(app)

    from fastapi.exceptions import RequestValidationError
    from fastapi.responses import JSONResponse

    @app.exception_handler(RequestValidationError)
    async def safe_validation_error(request, exc):
        return JSONResponse(
            status_code=422,
            content={
                "detail": [
                    {"loc": error["loc"], "type": error["type"], "msg": "Invalid input"}
                    for error in exc.errors()
                ]
            },
        )

    app.add_middleware(UploadBodyLimitMiddleware)
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS,
        allow_credentials=settings.CORS_ALLOW_CREDENTIALS,
        allow_methods=settings.CORS_ALLOW_METHODS,
        allow_headers=settings.CORS_ALLOW_HEADERS,
    )

    app.include_router(api_router, prefix=settings.API_V1_STR)

    add_pagination(app)

    return app


app = create_app()
