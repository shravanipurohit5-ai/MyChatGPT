
from typing import Literal, Optional
from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    message: str = Field(
        ...,
        min_length=1,
        max_length=10000
    )
    conversation_id: Optional[int] = None
    # Optional per-request AI provider/model selection. When omitted the
    # server uses the user's saved default, then AI_PROVIDER, then
    # Cloudflare (if configured), then local Ollama.
    provider: Optional[Literal["ollama", "cloudflare", "gemini", "openai"]] = None
    model: Optional[str] = Field(default=None, max_length=120)


class ChatSource(BaseModel):
    title: str
    url: str
    snippet: str = ""


class ChatResponse(BaseModel):
    conversation_id: int
    user_message: str
    ai_response: str
    provider: Optional[str] = None
    model: Optional[str] = None
    sources: list[ChatSource] = Field(default_factory=list)
    # MCP tool activity for this reply:
    # [{name, arguments, status, error, result_preview}]
    tool_activity: list[dict] = Field(default_factory=list)
    # Set only for image chats: id of the stored UploadedFile row.
    file_id: Optional[int] = None


class ConversationTitleUpdate(BaseModel):
    title: str = Field(
        ...,
        min_length=1,
        max_length=255
    )


class UserSettingsUpdate(BaseModel):
    default_provider: Optional[
        Literal["ollama", "cloudflare", "gemini", "openai"]
    ] = None
    default_model: Optional[str] = Field(default=None, max_length=120)
