"""System endpoints: AI model list, per-user AI defaults, MCP tools.

All require authentication. Provider availability is reported honestly:
cloud providers are "available" when their backend env keys are set,
Ollama is probed live (short timeout) for reachable models/capabilities.
No API keys are ever returned.
"""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from backend.app.api.auth import get_current_user
from backend.app.database.connection import get_db
from backend.app.database.models import User, UserSettings
from backend.app.schemas.chat import UserSettingsUpdate
from backend.app.services.llm_service import get_available_providers
from backend.app.services.mcp_manager import mcp_manager

router = APIRouter(prefix="/api", tags=["System"])


def _get_or_create_settings(db: Session, user_id: int) -> UserSettings:
    settings = db.query(UserSettings).filter(UserSettings.user_id == user_id).first()
    if settings is None:
        settings = UserSettings(user_id=user_id)
        db.add(settings)
        db.commit()
        db.refresh(settings)
    return settings


@router.get("/models")
async def list_models(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    providers = await get_available_providers()
    settings = db.query(UserSettings).filter(
        UserSettings.user_id == current_user.id
    ).first()
    return {
        "providers": providers,
        "mcp": {
            "available": mcp_manager.available,
            "tools": mcp_manager.tool_names(),
        },
        "user_default": (
            {"provider": settings.default_provider, "model": settings.default_model}
            if settings
            else {"provider": None, "model": None}
        ),
    }


@router.get("/settings")
def get_settings(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    settings = _get_or_create_settings(db, current_user.id)
    return {
        "default_provider": settings.default_provider,
        "default_model": settings.default_model,
    }


@router.put("/settings")
def update_settings(
    request: UserSettingsUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    settings = _get_or_create_settings(db, current_user.id)
    if request.default_provider is not None:
        settings.default_provider = request.default_provider
    if request.default_model is not None:
        cleaned = request.default_model.strip()
        settings.default_model = cleaned or None
    try:
        db.commit()
        db.refresh(settings)
    except Exception:
        db.rollback()
        raise HTTPException(status_code=500, detail="Unable to save settings.")
    return {
        "default_provider": settings.default_provider,
        "default_model": settings.default_model,
    }


@router.get("/mcp/tools")
def list_mcp_tools(
    current_user: User = Depends(get_current_user),
):
    return {
        "available": mcp_manager.available,
        "tools": [
            {
                "name": tool.name,
                "description": tool.description,
                "parameters": tool.input_schema,
            }
            for tool in mcp_manager.tools
        ],
    }
