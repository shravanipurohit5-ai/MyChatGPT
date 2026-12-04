


import base64
from datetime import datetime

from fastapi import (
    APIRouter,
    HTTPException,
    Depends,
    UploadFile,
    File,
    Form
)

from sqlalchemy.orm import Session

from backend.app.database.connection import get_db
from backend.app.database.models import Conversation, Message, User

from backend.app.schemas.chat import (
    ChatRequest,
    ChatResponse,
    ConversationTitleUpdate
)

from backend.app.services.llm_service import get_ai_response
from backend.app.api.auth import get_current_user


router = APIRouter(
    prefix="/api",
    tags=["AI Chat"]
)


# Get only conversations owned by the logged-in user
def get_user_conversation(
    conversation_id: int,
    user_id: int,
    db: Session
):
    conversation = db.query(Conversation).filter(
        Conversation.id == conversation_id,
        Conversation.user_id == user_id
    ).first()

    if conversation is None:
        raise HTTPException(
            status_code=404,
            detail="Conversation not found"
        )

    return conversation


# ==========================================
# API 1: Chat with AI
# ==========================================

@router.post("/chat", response_model=ChatResponse)
def chat_with_ai(
    request: ChatRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    try:
        if request.conversation_id is not None:
            conversation = get_user_conversation(
                request.conversation_id,
                current_user.id,
                db
            )
        else:
            conversation = Conversation(
                title=request.message[:50],
                user_id=current_user.id
            )
            db.add(conversation)
            db.flush()

        user_message = Message(
            conversation_id=conversation.id,
            role="user",
            content=request.message
        )

        db.add(user_message)
        db.flush()

        ai_response = get_ai_response(request.message)

        if ai_response.startswith("AI service error:"):
            raise HTTPException(
                status_code=503,
                detail="AI service is currently unavailable."
            )

        assistant_message = Message(
            conversation_id=conversation.id,
            role="assistant",
            content=ai_response
        )

        db.add(assistant_message)
        conversation.updated_at = datetime.now()

        db.commit()

        return ChatResponse(
            conversation_id=conversation.id,
            user_message=request.message,
            ai_response=ai_response
        )

    except HTTPException:
        db.rollback()
        raise

    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Unable to process chat request."
        )


# ==========================================
# API 2: Get User Conversations
# ==========================================

@router.get("/conversations")
def get_all_conversations(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    conversations = (
        db.query(Conversation)
        .filter(Conversation.user_id == current_user.id)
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
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    conversation = get_user_conversation(
        conversation_id,
        current_user.id,
        db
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
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    conversation = get_user_conversation(
        conversation_id,
        current_user.id,
        db
    )

    try:
        db.delete(conversation)
        db.commit()

        return {
            "message": "Conversation deleted successfully",
            "conversation_id": conversation_id
        }

    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Unable to delete conversation."
        )


# ==========================================
# API 5: Update Conversation Title
# ==========================================

@router.patch("/conversations/{conversation_id}/title")
def update_conversation_title(
    conversation_id: int,
    request: ConversationTitleUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    conversation = get_user_conversation(
        conversation_id,
        current_user.id,
        db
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

    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Unable to update conversation title."
        )


# ==========================================
# API 6: Chat with Image
# ==========================================

@router.post("/chat/image", response_model=ChatResponse)
async def chat_with_image(
    image: UploadFile = File(...),
    message: str = Form("Describe this image."),
    conversation_id: int | None = Form(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    try:
        allowed_types = [
            "image/jpeg",
            "image/png",
            "image/webp"
        ]

        if image.content_type not in allowed_types:
            raise HTTPException(
                status_code=400,
                detail="Only JPG, PNG and WEBP images are supported."
            )

        image_bytes = await image.read()

        if not image_bytes:
            raise HTTPException(
                status_code=400,
                detail="Uploaded image is empty."
            )

        if len(image_bytes) > 5 * 1024 * 1024:
            raise HTTPException(
                status_code=413,
                detail="Image size must be less than 5 MB."
            )

        encoded_image = base64.b64encode(
            image_bytes
        ).decode("utf-8")

        image_data_url = (
            f"data:{image.content_type};base64,{encoded_image}"
        )

        prompt = message.strip() or "Describe this image."

        if conversation_id is not None:
            conversation = get_user_conversation(
                conversation_id,
                current_user.id,
                db
            )
        else:
            conversation = Conversation(
                title=prompt[:50],
                user_id=current_user.id
            )
            db.add(conversation)
            db.flush()

        user_content = f"[Image: {image.filename}] {prompt}"

        user_message = Message(
            conversation_id=conversation.id,
            role="user",
            content=user_content
        )

        db.add(user_message)
        db.flush()

        ai_response = get_ai_response(
            prompt,
            image_data_url=image_data_url
        )

        if ai_response.startswith("AI service error:"):
            raise HTTPException(
                status_code=503,
                detail="AI service is currently unavailable."
            )

        assistant_message = Message(
            conversation_id=conversation.id,
            role="assistant",
            content=ai_response
        )

        db.add(assistant_message)
        conversation.updated_at = datetime.now()

        db.commit()

        return ChatResponse(
            conversation_id=conversation.id,
            user_message=user_content,
            ai_response=ai_response
        )

    except HTTPException:
        db.rollback()
        raise

    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Unable to process image request."
        )

    finally:
        await image.close()
