
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from backend.app.api.chat import router as chat_router
from backend.app.api.auth import router as auth_router


app = FastAPI(
    title="MyChatGPT API",
    description="Advanced GenAI and Agentic AI Assistant",
    version="1.0.0"
)


app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# API Routes
app.include_router(chat_router)
app.include_router(auth_router)


@app.get("/health")
def health():
    return {
        "status": "healthy",
        "application": "MyChatGPT"
    }


# React Production Frontend
PROJECT_ROOT = Path(__file__).resolve().parents[2]

FRONTEND_DIST = PROJECT_ROOT / "frontend" / "dist"

if not FRONTEND_DIST.exists():
    raise RuntimeError(
        f"Frontend build folder not found: {FRONTEND_DIST}"
    )

app.mount(
    "/",
    StaticFiles(directory=str(FRONTEND_DIST), html=True),
    name="frontend"
)

