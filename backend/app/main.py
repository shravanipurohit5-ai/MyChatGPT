
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from backend.app.api.chat import router as chat_router
from backend.app.api.auth import router as auth_router
from backend.app.api.system import router as system_router
from backend.app.core.middleware import SecurityMiddleware
from backend.app.services.ai_studio import router as ai_studio_router
from backend.app.services.mcp_manager import mcp_manager

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("mychatgpt.main")


@asynccontextmanager
async def lifespan(app):
    # Create tables on a fresh cloud database (no-op if they already exist).
    try:
        from backend.app.database.connection import Base, engine
        from backend.app.database import models  # noqa: F401  (registers tables)

        Base.metadata.create_all(bind=engine)
        logger.info("Database tables ready.")
    except Exception as exc:  # keep the API itself diagnosable, e.g. /health
        logger.warning("Could not create database tables at startup: %s", exc)

    # One shared MCP client for the whole process (never per-request).
    try:
        await mcp_manager.start()
    except Exception as exc:
        logger.warning("MCP manager failed to start: %s", exc)

    yield

    try:
        await mcp_manager.stop()
    except Exception as exc:
        logger.warning("MCP manager shutdown failed: %s", exc)


app = FastAPI(
    title="MyChatGPT API",
    description="Advanced GenAI and Agentic AI Assistant",
    version="1.0.0",
    lifespan=lifespan
)


# Allowed browser origins. In production the frontend is served by this
# same server (same origin), so CORS is only needed for local development
# or a separately hosted frontend. Override with CORS_ORIGINS
# (comma-separated) in the deployment environment.
_cors_origins = [
    origin.strip()
    for origin in os.getenv(
        "CORS_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173",
    ).split(",")
    if origin.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Body-size cap + rate limiting + security headers (see core/middleware).
app.add_middleware(SecurityMiddleware)


# API Routes
app.include_router(chat_router)
app.include_router(auth_router)
app.include_router(system_router)
app.include_router(ai_studio_router)


@app.get("/health")
def health():
    from backend.app.services.llm_service import provider_configured

    return {
        "status": "healthy",
        "application": "MyChatGPT",
        "mcp": {
            "available": mcp_manager.available,
            "tools": mcp_manager.tool_names(),
        },
        "ai_providers_configured": {
            name: provider_configured(name)
            for name in ("ollama", "cloudflare", "gemini", "openai")
        },
    }


# React Production Frontend
PROJECT_ROOT = Path(__file__).resolve().parents[2]

FRONTEND_DIST = PROJECT_ROOT / "frontend" / "dist"

if FRONTEND_DIST.exists():
    app.mount(
        "/",
        StaticFiles(directory=str(FRONTEND_DIST), html=True),
        name="frontend"
    )
else:
    # API-only mode (e.g. local backend development without a frontend
    # build). Production Docker images always contain the build.
    print(
        f"Warning: frontend build folder not found, serving API only: "
        f"{FRONTEND_DIST}"
    )

