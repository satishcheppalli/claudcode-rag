"""FastAPI application entry point — wires services and routes."""

from __future__ import annotations

import structlog
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from backend.config import loader
from backend.exceptions import AppException

# Configure structlog
structlog.configure(
    processors=[
        structlog.contextvars.merge_contextvars,
        structlog.processors.add_log_level,
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.dev.ConsoleRenderer() if True else structlog.processors.JSONRenderer(),
    ],
    wrapper_class=structlog.make_filtering_bound_logger(20),
    context_class=dict,
    logger_factory=structlog.PrintLoggerFactory(),
    cache_logger_on_first_use=True,
)

logger = structlog.get_logger(__name__)

app = FastAPI(
    title="RAG Platform",
    description="Multi-team Retrieval-Augmented Generation platform",
    version="1.0.0",
)

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── Global exception handlers ────────────────────────

@app.exception_handler(AppException)
async def app_exception_handler(request: Request, exc: AppException):
    logger.error("app_exception",
                 status_code=exc.status_code,
                 user_message=exc.message,
                 internal_detail=exc.internal_detail,
                 path=str(request.url),
                 method=request.method)
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error": True,
            "message": exc.message,
            "code": exc.__class__.__name__,
        })


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    logger.error("unhandled_exception",
                 error_type=type(exc).__name__,
                 error=str(exc),
                 path=str(request.url),
                 exc_info=True)
    return JSONResponse(
        status_code=500,
        content={
            "error": True,
            "message": "An unexpected error occurred. Please try again. "
                       "If the problem persists, contact your administrator.",
            "code": "UnexpectedException",
        })


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    fields = [str(e["loc"][-1]) for e in exc.errors()]
    return JSONResponse(
        status_code=422,
        content={
            "error": True,
            "message": f"Please check these fields and try again: {', '.join(fields)}",
            "code": "ValidationError",
        })


@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc: StarletteHTTPException):
    messages = {
        404: "The requested page or resource was not found.",
        405: "This action is not allowed.",
        500: "An unexpected server error occurred. Please try again.",
    }
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error": True,
            "message": messages.get(exc.status_code,
                                    "An error occurred. Please try again."),
            "code": f"HTTP{exc.status_code}",
        })


# ── Startup ──────────────────────────────────────────

@app.on_event("startup")
async def startup_event():
    """Initialise config, services, and register routes."""
    logger.info("startup_begin")

    # 1. Load config and secrets
    loader.startup()
    config = loader.get_config()

    # 2. Create services
    from backend.services.storage_service import StorageService
    from backend.services.indexing_service import IndexingService
    from backend.services.embedding_service import EmbeddingService
    from backend.services.vision_service import VisionService
    from backend.services.chat_service import ChatService
    from backend.services.document_service import DocumentService
    from backend.services.analytics_service import AnalyticsService
    from backend.services.admin_service import AdminService

    storage = StorageService(
        connection_string=loader.get_secret(
            config["azure"]["storage"]["connection_string_secret_name"]),
        container_name=config["azure"]["storage"]["container_name"],
    )

    indexing = IndexingService(
        endpoint=loader.get_secret(
            config["azure"]["search"]["endpoint_secret_name"]),
        api_key=loader.get_secret(
            config["azure"]["search"]["api_key_secret_name"]),
        index_prefix=config["azure"]["search"]["index_prefix"],
    )

    openai_endpoint = loader.get_secret(
        config["azure"]["openai"]["endpoint_secret_name"])
    openai_key = loader.get_secret(
        config["azure"]["openai"]["api_key_secret_name"])
    api_version = loader.get_secret(
        config["azure"]["openai"]["api_version_secret_name"])

    embedding = EmbeddingService(
        endpoint=openai_endpoint,
        api_key=openai_key,
        model=loader.get_secret(
            config["azure"]["openai"]["embedding_model_secret_name"]),
        api_version=api_version,
    )

    chat_svc = ChatService(
        endpoint=openai_endpoint,
        api_key=openai_key,
        model=loader.get_secret(
            config["azure"]["openai"]["chat_model_secret_name"]),
        api_version=api_version,
    )

    vision = VisionService(
        endpoint=openai_endpoint,
        api_key=openai_key,
        model=loader.get_secret(
            config["azure"]["openai"]["vision_model_secret_name"]),
        api_version=api_version,
    )

    documents = DocumentService()

    # Table service may be None if init failed
    table_service = None
    try:
        from azure.data.tables import TableServiceClient
        conn_str = loader.get_secret(
            config["azure"]["storage"]["connection_string_secret_name"])
        table_service = TableServiceClient.from_connection_string(conn_str)
    except Exception as e:
        logger.warning("table_service_init_failed", error=str(e))

    analytics = AnalyticsService(table_service=table_service, config=config)

    admin = AdminService(
        storage_service=storage,
        indexing_service=indexing,
        embedding_service=embedding,
        document_service=documents,
        vision_service=vision,
        analytics_service=analytics,
    )

    # Ensure search indices exist for all teams
    for team in loader.get_teams():
        try:
            indexing.ensure_index_exists(team)
        except Exception as e:
            logger.warning("index_init_failed", team=team, error=str(e))

    # 3. Register routes with injected services
    from backend.routers import auth, chat, files, admin as admin_router, teams

    chat.init_services(embedding, indexing, chat_svc, vision, analytics)
    files.init_services(storage, indexing, embedding, documents, vision, analytics)
    admin_router.init_services(admin, analytics, storage, indexing, embedding)
    teams.init_services(storage, analytics)

    app.include_router(auth.router)
    app.include_router(chat.router)
    app.include_router(files.router)
    app.include_router(admin_router.router)
    app.include_router(teams.router)

    logger.info("startup_complete",
                teams=loader.get_teams(),
                team_count=len(loader.get_teams()))


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("backend.main:app", host="0.0.0.0", port=8000, reload=True)
