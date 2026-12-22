

import asyncio
import logging
import os
import re
import uuid
from datetime import datetime
from pathlib import Path

from fastapi import (
    APIRouter,
    HTTPException,
    Depends,
    UploadFile,
    File,
    Form
)
from fastapi.responses import FileResponse

from sqlalchemy.orm import Session

from backend.app.database.connection import get_db
from backend.app.database.models import Conversation, Message, UploadedFile, User, UserSettings

from backend.app.schemas.chat import (
    ChatRequest,
    ChatResponse,
    ConversationTitleUpdate
)

from backend.app.services.chat_orchestrator import generate_assistant_reply
from backend.app.api.auth import get_current_user

logger = logging.getLogger("mychatgpt.chat")

router = APIRouter(
    prefix="/api",
    tags=["AI Chat"]
)

PROJECT_ROOT = Path(__file__).resolve().parents[3]


def _upload_root() -> Path:
    configured = os.getenv("UPLOAD_DIR")
    root = Path(configured) if configured else PROJECT_ROOT / "uploads"
    return root


def _user_defaults(db: Session, user_id: int):
    settings = db.query(UserSettings).filter(UserSettings.user_id == user_id).first()
    if settings:
        return settings.default_provider, settings.default_model
    return None, None


def _history_for(db: Session, conversation_id: int, limit: int = 12):
    """Most recent prior messages (oldest first) for model context."""
    rows = (
        db.query(Message)
        .filter(Message.conversation_id == conversation_id)
        .order_by(Message.id.desc())
        .limit(limit)
        .all()
    )
    rows.reverse()
    return [{"role": m.role, "content": m.content} for m in rows]


def _detect_image_type(data: bytes):
    """Sniff the real image type from magic bytes (never trust the
    client-declared content type alone)."""
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg", ".jpg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png", ".png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp", ".webp"
    return None, None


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


def _ensure_conversation(request_message, conversation_id, current_user, db):
    if conversation_id is not None:
        return get_user_conversation(conversation_id, current_user.id, db)
    conversation = Conversation(
        title=request_message[:50],
        user_id=current_user.id
    )
    db.add(conversation)
    db.flush()
    return conversation


# ==========================================
# API 1: Chat with AI
# ==========================================

@router.post("/chat", response_model=ChatResponse)
async def chat_with_ai(
    request: ChatRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    try:
        conversation = _ensure_conversation(
            request.message, request.conversation_id, current_user, db
        )

        # Context: prior turns only (current message is added below).
        history = _history_for(db, conversation.id)
        default_provider, default_model = _user_defaults(db, current_user.id)

        user_message = Message(
            conversation_id=conversation.id,
            role="user",
            content=request.message
        )
        db.add(user_message)
        db.flush()

        result = await generate_assistant_reply(
            request.message,
            history=history,
            provider=request.provider,
            model=request.model,
            default_provider=default_provider,
            default_model=default_model,
        )

        if result.error or not result.answer:
            raise HTTPException(
                status_code=result.http_status or 503,
                detail=result.error or "AI service is currently unavailable."
            )

        assistant_message = Message(
            conversation_id=conversation.id,
            role="assistant",
            content=result.answer,
            provider=result.provider,
            model=result.model,
            sources=result.sources or None,
            tool_activity=result.tool_activity or None,
        )

        db.add(assistant_message)
        conversation.updated_at = datetime.now()

        db.commit()

        return ChatResponse(
            conversation_id=conversation.id,
            user_message=request.message,
            ai_response=result.answer,
            provider=result.provider,
            model=result.model,
            sources=result.sources,
            tool_activity=result.tool_activity,
        )

    except HTTPException:
        db.rollback()
        raise

    except Exception:
        db.rollback()
        logger.exception("chat failed")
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

    # Files uploaded in this conversation (owner-checked via the
    # conversation ownership check above) so history can show images.
    files_by_message = {}
    for uploaded in db.query(UploadedFile).filter(
        UploadedFile.conversation_id == conversation_id,
        UploadedFile.user_id == current_user.id,
    ).all():
        if uploaded.message_id:
            files_by_message[uploaded.message_id] = uploaded.id

    return {
        "conversation_id": conversation.id,
        "title": conversation.title,
        "messages": [
            {
                "id": message.id,
                "role": message.role,
                "content": message.content,
                "created_at": message.created_at,
                "provider": message.provider,
                "model": message.model,
                "sources": message.sources or [],
                "tool_activity": message.tool_activity or [],
                "file_id": files_by_message.get(message.id),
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
        # Remove stored image bytes best-effort (rows cascade with the
        # conversation); a missing file must not block deletion.
        for uploaded in db.query(UploadedFile).filter(
            UploadedFile.conversation_id == conversation_id
        ).all():
            try:
                root = _upload_root().resolve()
                target = (root / uploaded.storage_path).resolve()
                if target.is_relative_to(root) and target.exists():
                    target.unlink()
            except OSError:
                pass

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
    provider: str | None = Form(None),
    model: str | None = Form(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    try:
        prompt = message.strip() or "Describe this image."

        conversation = _ensure_conversation(
            prompt, conversation_id, current_user, db
        )
        history = _history_for(db, conversation.id)
        default_provider, default_model = _user_defaults(db, current_user.id)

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

        detected_type, extension = _detect_image_type(image_bytes)
        if detected_type is None:
            raise HTTPException(
                status_code=400,
                detail="Only JPG, PNG and WEBP images are supported."
            )

        import base64

        encoded_image = base64.b64encode(image_bytes).decode("utf-8")
        image_data_url = f"data:{detected_type};base64,{encoded_image}"

        safe_filename = re.sub(
            r"[^A-Za-z0-9._-]", "_", Path(image.filename or "image").name
        )[:120] or "image"
        user_content = f"[Image: {safe_filename}] {prompt}"

        user_message = Message(
            conversation_id=conversation.id,
            role="user",
            content=user_content
        )
        db.add(user_message)
        db.flush()

        # Persist the upload under this user's own directory with a
        # generated name (never the client-supplied filename).
        storage_name = f"{uuid.uuid4().hex}{extension}"
        relative_path = f"{current_user.id}/{storage_name}"

        def _write_file():
            target = _upload_root() / relative_path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(image_bytes)

        await asyncio.to_thread(_write_file)

        uploaded = UploadedFile(
            user_id=current_user.id,
            conversation_id=conversation.id,
            message_id=user_message.id,
            original_filename=safe_filename,
            content_type=detected_type,
            size_bytes=len(image_bytes),
            storage_path=relative_path,
        )
        db.add(uploaded)
        db.flush()

        chosen_provider = provider.strip().lower() if provider and provider.strip() else None
        result = await generate_assistant_reply(
            prompt,
            history=history,
            image_data_url=image_data_url,
            provider=chosen_provider,
            model=model.strip() if model and model.strip() else None,
            default_provider=default_provider,
            default_model=default_model,
        )

        if result.error or not result.answer:
            raise HTTPException(
                status_code=result.http_status or 503,
                detail=result.error or "AI service is currently unavailable."
            )

        assistant_message = Message(
            conversation_id=conversation.id,
            role="assistant",
            content=result.answer,
            provider=result.provider,
            model=result.model,
            sources=result.sources or None,
            tool_activity=result.tool_activity or None,
        )

        db.add(assistant_message)
        conversation.updated_at = datetime.now()

        db.commit()

        return ChatResponse(
            conversation_id=conversation.id,
            user_message=user_content,
            ai_response=result.answer,
            provider=result.provider,
            model=result.model,
            sources=result.sources,
            tool_activity=result.tool_activity,
            file_id=uploaded.id,
        )

    except HTTPException:
        db.rollback()
        raise

    except Exception:
        db.rollback()
        logger.exception("image chat failed")
        raise HTTPException(
            status_code=500,
            detail="Unable to process image request."
        )

    finally:
        await image.close()


# ==========================================
# API 7: Download own uploaded image
# ==========================================

@router.get("/files/{file_id}")
def get_uploaded_file(
    file_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    uploaded = db.query(UploadedFile).filter(
        UploadedFile.id == file_id,
        UploadedFile.user_id == current_user.id,
    ).first()

    if uploaded is None:
        raise HTTPException(status_code=404, detail="File not found")

    root = _upload_root().resolve()
    target = (root / uploaded.storage_path).resolve()
    if not target.is_relative_to(root) or not target.exists():
        raise HTTPException(status_code=404, detail="File not found")

    return FileResponse(
        target,
        media_type=uploaded.content_type,
        filename=uploaded.original_filename or "image",
        headers={"Cache-Control": "private, max-age=3600"},
    )
