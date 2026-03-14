from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from services.user.dependencies import get_current_user
from services.user.models import User
from shared.database import get_db

from .schemas import (
    MarkReadRequest,
    NotificationListResponse,
    PreferenceResponse,
    PreferenceUpdateRequest,
)
from .service import (
    get_preferences,
    get_user_notifications,
    mark_notifications_read,
    update_preferences,
)

router = APIRouter()


@router.get("/", response_model=NotificationListResponse)
async def list_notifications(
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await get_user_notifications(db, current_user.id, page, size)


@router.post("/mark-read")
async def mark_read(
    body: MarkReadRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    count = await mark_notifications_read(db, current_user.id, body.notification_ids)
    return {"success": True, "updated": count}


@router.get("/preferences", response_model=list[PreferenceResponse])
async def list_preferences(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await get_preferences(db, current_user.id)


@router.put("/preferences/{event_type}", response_model=PreferenceResponse)
async def update_preference(
    event_type: str,
    body: PreferenceUpdateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await update_preferences(
        db, current_user.id, event_type, body.model_dump(exclude_unset=True)
    )
