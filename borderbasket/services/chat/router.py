import math
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from services.chat.schemas import (
    ChatRoomCreate,
    ChatRoomResponse,
    LocationRequest,
    MessageCreateRequest,
    MessageListResponse,
    MessageResponse,
    ViolationResponse,
)
from services.chat.service import (
    create_or_get_room,
    get_messages,
    get_user_violations,
    is_chat_suspended,
    mark_messages_read,
    send_location,
    send_message,
    upload_chat_image,
)
from services.user.dependencies import get_current_user
from services.user.models import User
from shared.database import get_db

router = APIRouter()


@router.post("/rooms", response_model=ChatRoomResponse, status_code=status.HTTP_201_CREATED)
async def create_room(
    body: ChatRoomCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    room = await create_or_get_room(
        db=db,
        transaction_id=body.transaction_id,
        user1_id=current_user.id,
        user2_id=body.participant_2_id,
    )
    return ChatRoomResponse(
        room_id=room.id,
        transaction_id=room.transaction_id,
        participant_ids=[room.participant_1_id, room.participant_2_id],
        is_active=room.is_active,
        created_at=room.created_at,
    )


@router.get("/rooms/{room_id}/messages", response_model=MessageListResponse)
async def list_messages(
    room_id: UUID,
    page: int = 1,
    size: int = 20,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    messages, total = await get_messages(db, room_id, page, size)
    return MessageListResponse(
        items=[MessageResponse.model_validate(m) for m in messages],
        total=total,
        page=page,
        size=size,
        pages=math.ceil(total / size) if size else 0,
    )


@router.post("/rooms/{room_id}/messages", response_model=MessageResponse)
async def create_message(
    room_id: UUID,
    body: MessageCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    suspended = await is_chat_suspended(db, room_id)
    if suspended:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Chat is currently suspended due to policy violations",
        )
    msg = await send_message(
        db=db,
        room_id=room_id,
        sender_id=current_user.id,
        content=body.content,
        message_type=body.message_type,
    )
    return MessageResponse.model_validate(msg)


@router.post("/rooms/{room_id}/messages/read", status_code=status.HTTP_200_OK)
async def read_messages(
    room_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    count = await mark_messages_read(db, room_id, current_user.id)
    return {"marked_read": count}


@router.post("/rooms/{room_id}/images", response_model=MessageResponse)
async def upload_image(
    room_id: UUID,
    file: UploadFile,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if file.content_type not in ("image/jpeg", "image/png", "image/webp", "image/gif"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only JPEG, PNG, WebP, and GIF images are accepted",
        )
    contents = await file.read()
    msg = await upload_chat_image(
        db=db,
        room_id=room_id,
        sender_id=current_user.id,
        file_bytes=contents,
        filename=file.filename or "image.bin",
        content_type=file.content_type or "image/jpeg",
    )
    return MessageResponse.model_validate(msg)


@router.post("/rooms/{room_id}/location", response_model=MessageResponse)
async def share_location(
    room_id: UUID,
    body: LocationRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    msg = await send_location(
        db=db,
        room_id=room_id,
        sender_id=current_user.id,
        lat=body.latitude,
        lng=body.longitude,
    )
    return MessageResponse.model_validate(msg)


@router.get("/violations", response_model=list[ViolationResponse])
async def list_violations(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    violations = await get_user_violations(db, current_user.id)
    return [
        ViolationResponse(
            violation_count=v.violation_count,
            action_taken=v.action_taken.value,
            reason=v.violation_type,
        )
        for v in violations
    ]
