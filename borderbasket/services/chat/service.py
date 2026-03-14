import logging
import math
from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from services.chat.filter import ContentFilter
from services.chat.models import ActionTaken, ChatMessage, ChatRoom, ChatViolation, MessageType
from shared.audit import AuditAction, audit
from shared.events.kafka import get_producer
from shared.s3 import upload_file
from shared.schemas.events import ChatViolationEvent

logger = logging.getLogger(__name__)

content_filter = ContentFilter()

_STRIKE_ACTIONS: dict[int, ActionTaken] = {
    1: ActionTaken.WARNING,
    2: ActionTaken.FORMAL_WARNING,
    3: ActionTaken.CHAT_SUSPENDED,
    4: ActionTaken.ACCOUNT_SUSPENDED,
}

CHAT_SUSPEND_HOURS = 24


async def create_or_get_room(
    db: AsyncSession,
    transaction_id: UUID,
    user1_id: UUID,
    user2_id: UUID,
) -> ChatRoom:
    result = await db.execute(
        select(ChatRoom).where(ChatRoom.transaction_id == transaction_id)
    )
    room = result.scalar_one_or_none()
    if room is not None:
        return room

    room = ChatRoom(
        transaction_id=transaction_id,
        participant_1_id=user1_id,
        participant_2_id=user2_id,
    )
    db.add(room)
    await db.flush()
    await db.refresh(room)
    return room


async def send_message(
    db: AsyncSession,
    room_id: UUID,
    sender_id: UUID,
    content: str,
    message_type: str = "TEXT",
) -> ChatMessage:
    is_clean, reason = content_filter.check_message(content)

    if not is_clean:
        return await _handle_violation(db, room_id, sender_id, content, reason or "Content policy violation")

    msg = ChatMessage(
        room_id=room_id,
        sender_id=sender_id,
        content=content,
        message_type=MessageType(message_type),
    )
    db.add(msg)
    await db.flush()
    await db.refresh(msg)
    await audit(
        db,
        action=AuditAction.CHAT_MESSAGE_SENT,
        user_id=sender_id,
        resource_type="chat_room",
        resource_id=room_id,
        detail=f"room={room_id}",
    )
    return msg


async def _handle_violation(
    db: AsyncSession,
    room_id: UUID,
    sender_id: UUID,
    content: str,
    reason: str,
) -> ChatMessage:
    count_result = await db.execute(
        select(func.count()).select_from(ChatViolation).where(
            ChatViolation.user_id == sender_id
        )
    )
    previous_count = count_result.scalar() or 0
    new_count = previous_count + 1

    action = _STRIKE_ACTIONS.get(new_count, ActionTaken.ACCOUNT_SUSPENDED)

    violation = ChatViolation(
        user_id=sender_id,
        room_id=room_id,
        message_content=content,
        violation_type=reason,
        violation_count=new_count,
        action_taken=action,
    )
    db.add(violation)

    if action == ActionTaken.CHAT_SUSPENDED:
        await db.execute(
            update(ChatRoom)
            .where(ChatRoom.id == room_id)
            .values(suspended_until=datetime.now(timezone.utc) + timedelta(hours=CHAT_SUSPEND_HOURS))
        )

    blocked_msg = ChatMessage(
        room_id=room_id,
        sender_id=sender_id,
        content="[Message blocked by content filter]",
        is_filtered=True,
        filtered_reason=reason,
        message_type=MessageType.TEXT,
    )
    db.add(blocked_msg)
    await db.flush()

    try:
        producer = await get_producer()
        await producer.publish(
            "chat-events",
            ChatViolationEvent(
                user_id=sender_id,
                violation_count=new_count,
                action_taken=action.value,
                timestamp=datetime.now(timezone.utc),
            ),
        )
    except Exception:
        logger.exception("Failed to publish ChatViolationEvent for user %s", sender_id)

    await audit(
        db,
        action=AuditAction.CHAT_VIOLATION,
        user_id=sender_id,
        resource_type="chat_room",
        resource_id=room_id,
        detail=f"strikes={new_count}",
    )
    await db.refresh(blocked_msg)
    return blocked_msg


async def get_messages(
    db: AsyncSession,
    room_id: UUID,
    page: int = 1,
    size: int = 20,
) -> tuple[list[ChatMessage], int]:
    count_result = await db.execute(
        select(func.count()).select_from(ChatMessage).where(ChatMessage.room_id == room_id)
    )
    total = count_result.scalar() or 0

    offset = (page - 1) * size
    result = await db.execute(
        select(ChatMessage)
        .where(ChatMessage.room_id == room_id)
        .order_by(ChatMessage.created_at.desc())
        .offset(offset)
        .limit(size)
    )
    messages = list(result.scalars().all())
    return messages, total


async def mark_messages_read(
    db: AsyncSession,
    room_id: UUID,
    user_id: UUID,
) -> int:
    result = await db.execute(
        update(ChatMessage)
        .where(
            ChatMessage.room_id == room_id,
            ChatMessage.sender_id != user_id,
            ChatMessage.is_read == False,  # noqa: E712
        )
        .values(is_read=True)
    )
    await db.flush()
    return result.rowcount  # type: ignore[return-value]


async def upload_chat_image(
    db: AsyncSession,
    room_id: UUID,
    sender_id: UUID,
    file_bytes: bytes,
    filename: str,
    content_type: str,
) -> ChatMessage:
    s3_key = await upload_file(
        data=file_bytes,
        filename=filename,
        content_type=content_type,
        folder=f"chat/{room_id}",
    )
    msg = ChatMessage(
        room_id=room_id,
        sender_id=sender_id,
        content="[Image]",
        message_type=MessageType.IMAGE,
        image_s3_key=s3_key,
    )
    db.add(msg)
    await db.flush()
    await db.refresh(msg)
    return msg


async def send_location(
    db: AsyncSession,
    room_id: UUID,
    sender_id: UUID,
    lat: float,
    lng: float,
) -> ChatMessage:
    msg = ChatMessage(
        room_id=room_id,
        sender_id=sender_id,
        content=f"[Location: {lat}, {lng}]",
        message_type=MessageType.LOCATION,
        latitude=lat,
        longitude=lng,
    )
    db.add(msg)
    await db.flush()
    await db.refresh(msg)
    return msg


async def get_user_violations(
    db: AsyncSession,
    user_id: UUID,
) -> list[ChatViolation]:
    result = await db.execute(
        select(ChatViolation)
        .where(ChatViolation.user_id == user_id)
        .order_by(ChatViolation.created_at.desc())
    )
    return list(result.scalars().all())


async def is_chat_suspended(db: AsyncSession, room_id: UUID) -> bool:
    result = await db.execute(
        select(ChatRoom.suspended_until).where(ChatRoom.id == room_id)
    )
    suspended_until = result.scalar_one_or_none()
    if suspended_until is None:
        return False
    return suspended_until > datetime.now(timezone.utc)
