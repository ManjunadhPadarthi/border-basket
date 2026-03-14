import enum
import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Enum, Float, ForeignKey, Integer, String, Text
from shared.models.base import UUID
from sqlalchemy.orm import Mapped, mapped_column

from shared.models.base import Base, TimestampMixin


class MessageType(str, enum.Enum):
    TEXT = "TEXT"
    IMAGE = "IMAGE"
    LOCATION = "LOCATION"


class ActionTaken(str, enum.Enum):
    WARNING = "WARNING"
    FORMAL_WARNING = "FORMAL_WARNING"
    CHAT_SUSPENDED = "CHAT_SUSPENDED"
    ACCOUNT_SUSPENDED = "ACCOUNT_SUSPENDED"


class ChatRoom(Base, TimestampMixin):
    __tablename__ = "chat_rooms"

    transaction_id: Mapped[uuid.UUID] = mapped_column(
        UUID(), unique=True, nullable=False, index=True
    )
    participant_1_id: Mapped[uuid.UUID] = mapped_column(
        UUID(), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    participant_2_id: Mapped[uuid.UUID] = mapped_column(
        UUID(), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    suspended_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ChatMessage(Base, TimestampMixin):
    __tablename__ = "chat_messages"

    room_id: Mapped[uuid.UUID] = mapped_column(
        UUID(), ForeignKey("chat_rooms.id", ondelete="CASCADE"), nullable=False, index=True
    )
    sender_id: Mapped[uuid.UUID] = mapped_column(
        UUID(), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    content: Mapped[str] = mapped_column(Text, nullable=False)
    is_filtered: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    filtered_reason: Mapped[str | None] = mapped_column(String(512), nullable=True)
    is_read: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    message_type: Mapped[MessageType] = mapped_column(
        Enum(MessageType, name="message_type_enum", create_constraint=True),
        default=MessageType.TEXT,
        server_default=MessageType.TEXT.value,
    )
    image_s3_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)


class ChatViolation(Base, TimestampMixin):
    __tablename__ = "chat_violations"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    room_id: Mapped[uuid.UUID] = mapped_column(
        UUID(), ForeignKey("chat_rooms.id", ondelete="CASCADE"), nullable=False, index=True
    )
    message_content: Mapped[str] = mapped_column(Text, nullable=False)
    violation_type: Mapped[str] = mapped_column(String(255), nullable=False)
    violation_count: Mapped[int] = mapped_column(Integer, nullable=False)
    action_taken: Mapped[ActionTaken] = mapped_column(
        Enum(ActionTaken, name="action_taken_enum", create_constraint=True), nullable=False
    )
