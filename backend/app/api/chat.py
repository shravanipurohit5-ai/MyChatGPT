
from datetime import datetime

from fastapi import APIRouter, HTTPException, Depends
from sqlalchemy.orm import Session

from backend.app.database.connection import get_db
from backend.app.database.models import Conversation, Message

from backend.app.schemas.chat import (
    ChatRequest,
    ChatResponse,
    ConversationTitleUpdate
)

from backend.app.services.llm_service import get_ai_response


router = APIRouter(
    prefix="/api",
    tags=["AI Chat"]
)


# ==========================================
# API 1: Chat with AI
# ==========================================

@router.post("/chat", response_model=ChatResponse)
def chat_with_ai(
    request: ChatRequest,
    db: Session = Depends(get_db)
):
    try:
        # Find existing conversation or create new one
        if request.conversation_id is not None:

            conversation = db.query(Conversation).filter(
                Conversation.id == request.conversation_id
            ).first()

            if conversation is None:
                raise HTTPException(
                    status_code=404,
                    detail="Conversation not found"
                )

        else:
            conversation = Conversation(
                title=request.message[:50]
            )

            db.add(conversation)
            db.flush()

        # Save user message
        user_message = Message(
            conversation_id=conversation.id,
            role="user",
            content=request.message
        )

        db.add(user_message)
        db.flush()

        # Generate AI response
        ai_response = get_ai_response(request.message)

        if ai_response.startswith("AI service error:"):
            raise HTTPException(
                status_code=503,
                detail=ai_response
            )

        # Save AI response
        assistant_message = Message(
            conversation_id=conversation.id,
            role="assistant",
            content=ai_response
        )

        db.add(assistant_message)

        # Update conversation timestamp
        conversation.updated_at = datetime.now()

        # Save everything in MySQL
        db.commit()

        return ChatResponse(
            conversation_id=conversation.id,
            user_message=request.message,
            ai_response=ai_response
        )

    except HTTPException:
        db.rollback()
        raise

    except Exception as e:
        db.rollback()

        raise HTTPException(
            status_code=500,
            detail=str(e)
        )


# ==========================================
# API 2: Get All Conversations
# ==========================================

@router.get("/conversations")
def get_all_conversations(
    db: Session = Depends(get_db)
):

    conversations = (
        db.query(Conversation)
        .order_by(Conversation.updated_at.desc())
        .all()
    )

    return {
        "total_conversations": len(conversations),

        "conversations": [
            {
                "id": conversation.id,
                "title": conversation.title,
                "created_at": conversation.created_at,
                "updated_at": conversation.updated_at
            }

            for conversation in conversations
        ]
    }


# ==========================================
# API 3: Get Conversation History
# ==========================================

@router.get("/conversations/{conversation_id}")
def get_conversation_history(
    conversation_id: int,
    db: Session = Depends(get_db)
):

    conversation = (
        db.query(Conversation)
        .filter(Conversation.id == conversation_id)
        .first()
    )

    if conversation is None:
        raise HTTPException(
            status_code=404,
            detail="Conversation not found"
        )

    messages = (
        db.query(Message)
        .filter(Message.conversation_id == conversation_id)
        .order_by(Message.created_at.asc(), Message.id.asc())
        .all()
    )

    return {
        "conversation_id": conversation.id,
        "title": conversation.title,

        "messages": [
            {
                "id": message.id,
                "role": message.role,
                "content": message.content,
                "created_at": message.created_at
            }

            for message in messages
        ]
    }


# ==========================================
# API 4: Delete Conversation
# ==========================================

@router.delete("/conversations/{conversation_id}")
def delete_conversation(
    conversation_id: int,
    db: Session = Depends(get_db)
):

    conversation = (
        db.query(Conversation)
        .filter(Conversation.id == conversation_id)
        .first()
    )

    if conversation is None:
        raise HTTPException(
            status_code=404,
            detail="Conversation not found"
        )

    try:
        db.delete(conversation)
        db.commit()

        return {
            "message": "Conversation deleted successfully",
            "conversation_id": conversation_id
        }

    except Exception as e:
        db.rollback()

        raise HTTPException(
            status_code=500,
            detail=str(e)
        )


# ==========================================
# API 5: Update Conversation Title
# ==========================================

@router.patch("/conversations/{conversation_id}/title")
def update_conversation_title(
    conversation_id: int,
    request: ConversationTitleUpdate,
    db: Session = Depends(get_db)
):

    conversation = (
        db.query(Conversation)
        .filter(Conversation.id == conversation_id)
        .first()
    )

    if conversation is None:
        raise HTTPException(
            status_code=404,
            detail="Conversation not found"
        )

    new_title = request.title.strip()

    if not new_title:
        raise HTTPException(
            status_code=422,
            detail="Title cannot be empty"
        )

    try:
        conversation.title = new_title

        db.commit()
        db.refresh(conversation)

        return {
            "message": "Conversation title updated successfully",
            "conversation_id": conversation.id,
            "new_title": conversation.title
        }

    except Exception as e:
        db.rollback()

        raise HTTPException(
            status_code=500,
            detail=str(e)
        )

