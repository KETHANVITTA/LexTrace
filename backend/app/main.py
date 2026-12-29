import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.httpsredirect import HTTPSRedirectMiddleware

from . import models  # noqa: F401  (register tables)
from .config import check_production, get_settings
from .db import Base, engine
from .logging_config import configure_logging
from .routers import admin, analysis, auth, chat, documents

_settings = get_settings()
configure_logging(_settings.log_level)


@asynccontextmanager
async def lifespan(_: FastAPI):
    problems = check_production(_settings)
    if problems:
        raise RuntimeError("Refusing to start in production: " + "; ".join(problems))
    if _settings.auto_create_tables:
        Base.metadata.create_all(engine)  # production uses `alembic upgrade head`
    yield


app = FastAPI(title="Clause: Legal Document Intelligence", version="1.0.0", lifespan=lifespan)
if _settings.force_https:
    app.add_middleware(HTTPSRedirectMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in _settings.cors_origins.split(",")],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    if request.url.path.startswith("/api"):
        response.headers.setdefault("Cache-Control", "no-store")  # legal content must not sit in shared caches
    if _settings.force_https:
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    return response


for r in (auth.router, documents.router, chat.router, analysis.router, admin.router):
    app.include_router(r)


@app.get("/api/health")
def health():
    return {"status": "ok"}


logging.getLogger("httpx").setLevel(logging.WARNING)
