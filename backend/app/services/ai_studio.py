from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from backend.app.api.auth import get_current_user
from backend.app.database.models import User

from backend.app.services.ai_agent import (
    get_agent_list,
    run_agent,
    run_ai_team,
)


router = APIRouter(
    prefix="/api/ai-studio",
    tags=["AI Studio"],
)


class AgentChatRequest(BaseModel):
    agent_id: str = Field(
        min_length=1,
        max_length=50,
    )

    message: str = Field(
        min_length=1,
        max_length=8000,
    )


class TeamChatRequest(BaseModel):
    message: str = Field(
        min_length=1,
        max_length=8000,
    )


@router.get("/agents")
def list_agents(
    current_user: User = Depends(get_current_user),
):
    return {
        "agents": get_agent_list()
    }


@router.post("/chat")
async def agent_chat(
    request: AgentChatRequest,
    current_user: User = Depends(get_current_user),
):
    try:
        answer = await run_agent(
            request.agent_id,
            request.message.strip(),
        )

        if answer.startswith("AI service error:"):
            raise HTTPException(
                status_code=503,
                detail=answer,
            )

        return {
            "agent_id": request.agent_id,
            "response": answer,
        }

    except ValueError as error:
        raise HTTPException(
            status_code=400,
            detail=str(error),
        )

    except HTTPException:
        raise

    except Exception as error:
        print("AI Studio error:", str(error))

        raise HTTPException(
            status_code=500,
            detail="AI Studio request failed.",
        )


@router.post("/team")
async def ai_team_chat(
    request: TeamChatRequest,
    current_user: User = Depends(get_current_user),
):
    try:
        results = await run_ai_team(
            request.message.strip()
        )

        return {
            "results": results
        }

    except RuntimeError as error:
        raise HTTPException(
            status_code=503,
            detail=str(error),
        )

    except Exception as error:
        print("AI Team error:", str(error))

        raise HTTPException(
            status_code=500,
            detail="AI Team request failed.",
        )