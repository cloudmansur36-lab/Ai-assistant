"""RobinX AI backend entrypoint."""
from __future__ import annotations

import logging
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import APIRouter, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api.v1 import (
    admin,
    auth,
    billing,
    calls,
    health,
    internal,
    live,
    notifications,
    rules,
    telephony,
    users,
)
from app.core.config import settings
from app.core.db import init_db
from app.core.errors import install_error_handlers
from app.core.ratelimit import RateLimiter

logging.basicConfig(
    level=getattr(logging, settings.log_level.upper(), logging.INFO),
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger("robinx")


@asynccontextmanager
async def lifespan(_: FastAPI):
    if settings.auto_migrate:
        await init_db()
        logger.info("database migrations applied")
    if settings.env == "production" and settings.secret_key.startswith("dev-"):
        logger.error("SECRET_KEY is still the development default — refusing unsafe production run")
        raise RuntimeError("Set SECRET_KEY before running in production")
    yield


app = FastAPI(
    title="RobinX AI API",
    version="1.0.0",
    description=(
        "AI calling assistant platform: Android screening, cloud telephony, Gemini Live "
        "voice sessions, call intelligence, multilingual transcripts and billing."
    ),
    lifespan=lifespan,
    docs_url="/docs",
    openapi_url="/openapi.json",
)

install_error_handlers(app)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

limiter = RateLimiter(limit=settings.rate_limit_per_minute, window_seconds=60)


@app.middleware("http")
async def rate_limit_and_timing(request: Request, call_next):
    if request.url.path.startswith(("/api/", "/ws/")):
        identity = request.headers.get("x-forwarded-for", "").split(",")[0].strip() or (
            request.client.host if request.client else "unknown"
        )
        allowed, retry_after = limiter.hit(f"{identity}:{request.url.path.split('/')[3] if len(request.url.path.split('/')) > 3 else 'root'}")
        if not allowed:
            return JSONResponse(
                status_code=429,
                content={
                    "error": {
                        "code": "rate_limited",
                        "message": "Too many requests",
                        "details": {"retry_after_seconds": retry_after},
                    }
                },
                headers={"Retry-After": str(retry_after)},
            )
    started = time.perf_counter()
    response = await call_next(request)
    response.headers["X-Response-Time-ms"] = f"{(time.perf_counter() - started) * 1000:.1f}"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    if request.url.path.startswith("/api/"):
        response.headers.setdefault("Cache-Control", "no-store")
    return response


api = APIRouter(prefix="/api/v1")
for module in (auth, users, rules, calls, telephony, billing, notifications, admin, health, internal):
    api.include_router(module.router)

app.include_router(api)
app.include_router(live.router)


@app.get("/", include_in_schema=False)
async def root():
    return {
        "name": settings.app_name,
        "tagline": settings.brand_tagline,
        "docs": "/docs",
        "health": "/api/v1/health",
    }


# Serve the built admin dashboard if it has been compiled.
_admin_dist = Path(__file__).resolve().parents[2] / "admin-web" / "dist"
if _admin_dist.is_dir():
    app.mount("/admin", StaticFiles(directory=str(_admin_dist), html=True), name="admin")
else:  # pragma: no cover - dev convenience
    @app.get("/admin", include_in_schema=False)
    async def admin_placeholder():
        return JSONResponse(
            {
                "message": "Admin dashboard is not built. Run `npm install && npm run build` in admin-web/.",
                "api_docs": "/docs",
            }
        )
