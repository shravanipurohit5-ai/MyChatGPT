
from typing import Optional
from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    message: str = Field(
        ...,
        min_length=1,
        max_length=10000
    )
    conversation_id: Optional[int] = None


class ChatResponse(BaseModel):
    conversation_id: int
    user_message: str
    ai_response: str


class ConversationTitleUpdate(BaseModel):
    title: str = Field(
        ...,
        min_length=1,
        max_length=255
    )

