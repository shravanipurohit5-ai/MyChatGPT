
from datetime import datetime

from sqlalchemy import (
    Column,
    Integer,
    JSON,
    String,
    Text,
    DateTime,
    ForeignKey,
    func
)

from sqlalchemy.orm import relationship

from backend.app.database.connection import Base


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)

    name = Column(String(100), nullable=False)

    email = Column(
        String(150),
        unique=True,
        index=True,
        nullable=False
    )

    password_hash = Column(String(255), nullable=True)

    created_at = Column(
        DateTime,
        server_default=func.now(),
        nullable=False
    )

    conversations = relationship(
        "Conversation",
        back_populates="user",
        cascade="all, delete-orphan"
    )

    settings = relationship(
        "UserSettings",
        back_populates="user",
        uselist=False,
        cascade="all, delete-orphan"
    )

    uploaded_files = relationship(
        "UploadedFile",
        back_populates="user",
        cascade="all, delete-orphan"
    )


class Conversation(Base):
    __tablename__ = "conversations"

    id = Column(Integer, primary_key=True, index=True)

    title = Column(String(255), default="New Chat")

    # Indexed: every conversation query filters by owner. The column is
    # NOT NULL for new databases; database/migrate.py converts existing
    # databases only after verifying there are zero owner-less rows.
    user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )

    created_at = Column(
        DateTime,
        server_default=func.now(),
        nullable=False
    )

    updated_at = Column(
        DateTime,
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False
    )

    user = relationship(
        "User",
        back_populates="conversations"
    )

    messages = relationship(
        "Message",
        back_populates="conversation",
        cascade="all, delete-orphan"
    )

    uploaded_files = relationship(
        "UploadedFile",
        back_populates="conversation",
        cascade="all, delete-orphan"
    )


class Message(Base):
    __tablename__ = "messages"

    id = Column(Integer, primary_key=True, index=True)

    conversation_id = Column(
        Integer,
        ForeignKey("conversations.id", ondelete="CASCADE"),
        nullable=False
    )

    role = Column(String(20), nullable=False)

    content = Column(Text, nullable=False)

    # Provenance for assistant answers (additive, nullable for old rows).
    provider = Column(String(50), nullable=True)
    model = Column(String(100), nullable=True)

    # JSON lists on assistant messages: search sources
    # ([{title, url, snippet}]) and MCP tool activity
    # ([{name, arguments, status, ...}]).
    sources = Column(JSON, nullable=True)
    tool_activity = Column(JSON, nullable=True)

    created_at = Column(
        DateTime,
        server_default=func.now(),
        nullable=False
    )

    conversation = relationship(
        "Conversation",
        back_populates="messages"
    )

    uploaded_file = relationship(
        "UploadedFile",
        back_populates="message",
        uselist=False,
        cascade="all, delete-orphan"
    )


class UserSettings(Base):
    """One settings row per user (AI provider/model defaults)."""

    __tablename__ = "user_settings"

    id = Column(Integer, primary_key=True, index=True)

    user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        unique=True,
        index=True,
        nullable=False
    )

    default_provider = Column(String(50), nullable=True)
    default_model = Column(String(100), nullable=True)

    created_at = Column(
        DateTime,
        server_default=func.now(),
        nullable=False
    )

    updated_at = Column(
        DateTime,
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False
    )

    user = relationship("User", back_populates="settings")


class UploadedFile(Base):
    """Metadata for an image uploaded by a specific user.

    The bytes live on disk under uploads/<user_id>/ with a generated
    name; this row is the ownership record every read must check.
    """

    __tablename__ = "uploaded_files"

    id = Column(Integer, primary_key=True, index=True)

    user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False
    )

    conversation_id = Column(
        Integer,
        ForeignKey("conversations.id", ondelete="CASCADE"),
        index=True,
        nullable=True
    )

    message_id = Column(
        Integer,
        ForeignKey("messages.id", ondelete="CASCADE"),
        unique=True,
        nullable=True
    )

    original_filename = Column(String(255), nullable=True)
    content_type = Column(String(50), nullable=False)
    size_bytes = Column(Integer, nullable=False)
    storage_path = Column(String(500), nullable=False)

    created_at = Column(
        DateTime,
        server_default=func.now(),
        nullable=False
    )

    user = relationship("User", back_populates="uploaded_files")
    conversation = relationship("Conversation", back_populates="uploaded_files")
    message = relationship("Message", back_populates="uploaded_file")
