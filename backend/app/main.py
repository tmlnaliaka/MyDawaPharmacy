import logging
import time
import uuid
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from prometheus_fastapi_instrumentator import Instrumentator
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address

from .api.v1 import api_router
from .api.v1.endpoints.auth import get_current_active_user
from .core.config import settings
from .core.middleware import InputSanitizationMiddleware, SecurityHeadersMiddleware
from .db.base import Base, engine, get_db
from .models.models import User
from sqlalchemy import text
from sqlalchemy.orm import Session

if "sqlite" in settings.DATABASE_URL:
    Base.metadata.create_all(bind=engine)

BASE_DIR = Path(__file__).resolve().parents[2]
FRONTEND_DIR = BASE_DIR / "frontend"
if not FRONTEND_DIR.exists():
    # Inside Docker container (/app/app/main.py -> /app/frontend)
    alt = Path(__file__).resolve().parents[1] / "frontend"
    if alt.exists():
        FRONTEND_DIR = alt

PAGES_DIR = FRONTEND_DIR / "pages"
JS_DIR = FRONTEND_DIR / "js"
CSS_DIR = FRONTEND_DIR / "css"
COMPONENTS_DIR = FRONTEND_DIR / "components"

limiter = Limiter(key_func=get_remote_address, default_limits=[f"{settings.RATE_LIMIT_PER_MINUTE}/minute"])


def _build_cors_origins() -> list[str]:
    raw = settings.CORS_ORIGINS
    if not raw or raw.strip() == "*":
        return ["*"]
    return [o.strip() for o in raw.split(",") if o.strip()]


_cors_origins = _build_cors_origins()
_cors_allow_credentials = _cors_origins != ["*"]

app = FastAPI(
    title=settings.PROJECT_NAME,
    description="PharmForYou Digital Pharmacy Platform",
    version=settings.VERSION,
    openapi_url=f"{settings.API_V1_STR}/openapi.json",
)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(InputSanitizationMiddleware)

app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=_cors_allow_credentials,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Request-ID", "X-Mpesa-Callback-Secret"],
)

Instrumentator().instrument(app)

app.include_router(api_router, prefix=settings.API_V1_STR)


logger = logging.getLogger("pharmforyou.app")


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    request_id = getattr(request.state, "request_id", None) or uuid.uuid4().hex
    logger.exception(
        "Unhandled exception on %s %s [request_id=%s]",
        request.method,
        request.url.path,
        request_id,
    )
    return JSONResponse(
        status_code=500,
        content={"detail": "Internal server error", "request_id": request_id},
        headers={"X-Request-ID": request_id},
    )


@app.get("/health", response_model_exclude_none=True)
def health_check():
    return {"status": "healthy", "version": settings.VERSION, "currency": settings.DEFAULT_CURRENCY}


@app.get("/ready", response_model_exclude_none=True)
def readiness_check(db: Session = Depends(get_db)):
    started = time.perf_counter()
    try:
        db.execute(text("SELECT 1"))
    except Exception as exc:
        logger.warning("Readiness database check failed: %s", type(exc).__name__)
        raise HTTPException(status_code=503, detail="Database unavailable")
    latency_ms = round((time.perf_counter() - started) * 1000, 2)
    return {"status": "ready", "database": "connected", "db_latency_ms": latency_ms}


@app.get("/metrics", include_in_schema=False)
def metrics(current_user: User = Depends(get_current_active_user)):
    roles = [r.name for r in current_user.roles]
    if "admin" not in roles:
        raise HTTPException(status_code=403, detail="Admin access required")
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)


def _resolve_frontend_file(path: str) -> Path | None:
    """Map a URL path to a file under frontend/. Returns None if not found or unsafe."""
    path = path.strip("/")
    if not path or ".." in path.split("/"):
        return None

    if path.startswith("pages/"):
        path = path[6:]

    if path.startswith("js/"):
        candidate = JS_DIR / Path(path).name
    elif path.startswith("css/"):
        candidate = CSS_DIR / Path(path).name
    elif path.startswith("components/"):
        candidate = COMPONENTS_DIR / path[len("components/") :]
    else:
        candidate = PAGES_DIR / path
        if not candidate.exists() and not path.endswith(".html"):
            html_candidate = PAGES_DIR / f"{path}.html"
            if html_candidate.exists():
                candidate = html_candidate

    if not candidate.exists() or not candidate.is_file():
        return None

    try:
        candidate.resolve().relative_to(FRONTEND_DIR.resolve())
    except ValueError:
        return None

    return candidate


_CACHEABLE_STATIC_EXTS = {".css", ".js", ".svg", ".png", ".jpg", ".jpeg", ".webp", ".ico", ".woff2"}


def _serve_static(path: str):
    file = _resolve_frontend_file(path)
    if file:
        headers = {"Cache-Control": "public, max-age=300"} if file.suffix.lower() in _CACHEABLE_STATIC_EXTS else None
        return FileResponse(file, headers=headers)
    return None


@app.get("/", include_in_schema=False)
async def serve_root():
    index = PAGES_DIR / "index.html"
    if index.exists():
        return FileResponse(index)
    return {"detail": "Not found"}


@app.api_route("/api/{full_path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"], include_in_schema=False)
async def api_not_found(full_path: str):
    raise HTTPException(status_code=404, detail="Not found")


@app.get("/{full_path:path}", include_in_schema=False)
async def serve_frontend(full_path: str):
    static = _serve_static(full_path)
    if static:
        return static
    raise HTTPException(status_code=404, detail="Not found")
