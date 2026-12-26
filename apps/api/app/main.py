from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import process_bootstrap
from app.core.app_version_gate import AppVersionGateMiddleware
from app.core.body_limit import RequestBodyLimitMiddleware
from app.core.compression import CompressionMiddleware
from app.core.config import cors_allow_origins, get_settings
from app.core.domain_errors import register_domain_error_handler
from app.core.request_id import RequestIdMiddleware
from app.core.rest_rate_limit import RestRateLimitMiddleware
from app.core.security_headers import SecurityHeadersMiddleware
from app.core.unavailable import register_unavailable_handlers
from app.modules.account import api as auth
from app.modules.analytics import api as analytics
from app.modules.attachments import api as attachments
from app.modules.billing import api as webhooks
from app.modules.chat import api as chats
from app.modules.chat.transport import stream_api as chat_stream
from app.modules.chat.transport import ws_api as ws
from app.modules.images import api as images
from app.modules.link_preview import api as link_preview
from app.modules.math.calculator import api as calculator
from app.modules.memory import api as memories
from app.modules.notifications import api as users
from app.modules.sharing import api as sharing
from app.modules.sharing import public_api as sharing_page
from app.modules.speech import api as speech
from app.modules.speech import dictation_api as speech_dictation
from app.modules.speech import live_socket as speech_live_socket
from app.modules.todos import api as todos
from app.routers import (
    admin,
    health,
    legal,
    models,
)

# Routes that take a photo or audio clip in the body. Everything else gets
# the small JSON cap (``max_request_body_bytes``); these get
# ``max_upload_request_body_bytes``. Each route still enforces its own exact
# limit — this only stops a body from being buffered past the cap.
UPLOAD_BODY_PATHS = (
    r"/speech/transcribe",
    r"/attachments/[^/]+/upload",
)


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings = get_settings()
    await process_bootstrap.initialize_process(settings)
    role = process_bootstrap.validate_process_role(settings)
    if role in ("all", "worker"):
        await process_bootstrap.start_worker_runtime(settings)
    yield
    await process_bootstrap.shutdown_process(stop_worker=role in ("all", "worker"))


def create_app() -> FastAPI:
    settings = get_settings()
    # Hide OpenAPI/Swagger on production — reduces scanner surface. Dev/staging
    # keep /docs for local exploration.
    docs_enabled = settings.environment != "production"
    app = FastAPI(
        title="Recall API",
        version="0.1.0",
        lifespan=lifespan,
        docs_url="/docs" if docs_enabled else None,
        redoc_url="/redoc" if docs_enabled else None,
        openapi_url="/openapi.json" if docs_enabled else None,
        # FastAPI's own body cap (0.164) is one number for every route; ours is per path
        # (core/body_limit.py: 1 MiB, the upload routes 12 MiB) and each upload route
        # holds its exact limit, so the framework's stays off.
        max_body_size=None,
    )

    cors_origins = cors_allow_origins(settings)
    # Middleware is outermost-last: rate-limit must sit *inside* CORS so a 429
    # still gets Access-Control-* headers (browsers otherwise report a network
    # error). Security headers wrap the whole stack last. The body cap is
    # innermost so its 413 still carries CORS / request-id / security headers.
    app.add_middleware(RequestBodyLimitMiddleware, upload_paths=UPLOAD_BODY_PATHS)
    app.add_middleware(RestRateLimitMiddleware)
    # Inside the request id (a 426 is logged with its build), outside the rate limit (an
    # old build is refused before it spends any of its budget).
    app.add_middleware(
        AppVersionGateMiddleware,
        minimum=settings.min_app_version,
        app_store_url=settings.share_app_store_url,
        play_store_url=settings.share_play_store_url,
    )
    app.add_middleware(RequestIdMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins,
        # Credentials cannot be used with wildcard origins; only enable when
        # an explicit allow-list is configured (prod requires that).
        allow_credentials=cors_origins != ["*"],
        # Explicit method/header allowlists — `["*"]` here reflects every
        # method/header the client might use and lets the browser block the
        # rest, instead of echoing whatever the client sends.
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=[
            "Authorization",
            "Content-Type",
            "X-Request-ID",
            "X-CSRF-Token",
            "X-App-Version",
        ],
    )
    # Baseline security headers (nosniff / no-frame / no-referrer / HSTS in
    # production behind TLS). Added last so it wraps the whole stack on the
    # way out; per-route headers that already set one are not overridden.
    app.add_middleware(
        SecurityHeadersMiddleware,
        enable_hsts=settings.environment == "production",
    )
    # Outermost: every JSON body the stack produces, error replies included, leaves
    # gzipped for a client that accepts it. Streams and sockets pass untouched.
    app.add_middleware(CompressionMiddleware)
    register_unavailable_handlers(app)
    register_domain_error_handler(app)

    app.include_router(health.router)
    app.include_router(legal.router)
    app.include_router(auth.router)
    app.include_router(admin.router)
    app.include_router(analytics.router)
    app.include_router(webhooks.router)
    app.include_router(users.router)
    app.include_router(link_preview.router)
    # Before chats: ``/chats/shares`` is no chat id.
    app.include_router(sharing.router)
    app.include_router(sharing_page.router)
    app.include_router(chats.router)
    app.include_router(chat_stream.router)
    app.include_router(calculator.router)
    app.include_router(memories.router)
    app.include_router(models.router)
    app.include_router(todos.router)
    app.include_router(attachments.router)
    app.include_router(speech.router)
    app.include_router(speech_live_socket.router)
    app.include_router(speech_dictation.router)
    app.include_router(images.router)
    app.include_router(ws.router)

    return app


app = create_app()
