import math
from uuid import UUID

from fastapi import APIRouter, Depends, Query, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from services.request.models import RequestStatus
from services.request.schemas import (
    MatchResponse,
    NegotiationCreateInput,
    NegotiationRespondInput,
    NegotiationResponse,
    RequestCreateInput,
    RequestResponse,
)
from services.request.service import (
    create_negotiation,
    create_request,
    find_matches,
    get_matches,
    get_my_requests,
    get_request_by_id,
    respond_to_negotiation,
    search_requests,
    upload_request_photo,
)
from services.user.dependencies import get_current_user
from services.user.models import User
from shared.database import get_db
from shared.schemas.common import PaginatedResponse

router = APIRouter()


@router.post("/", response_model=RequestResponse, status_code=201)
async def create_delivery_request(
    data: RequestCreateInput,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> RequestResponse:
    return await create_request(db, user, data)


@router.get("/", response_model=PaginatedResponse[RequestResponse])
async def list_requests(
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    destination: str | None = Query(None),
    status: RequestStatus | None = Query(None),
    min_budget: int | None = Query(None, ge=0),
    max_budget: int | None = Query(None, ge=0),
    db: AsyncSession = Depends(get_db),
) -> PaginatedResponse[RequestResponse]:
    items, total = await search_requests(
        db,
        page=page,
        size=size,
        destination=destination,
        status_filter=status,
        min_budget=min_budget,
        max_budget=max_budget,
    )
    return PaginatedResponse(
        items=items,
        total=total,
        page=page,
        size=size,
        pages=math.ceil(total / size) if total else 0,
    )


@router.get("/me/requests", response_model=PaginatedResponse[RequestResponse])
async def my_requests(
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> PaginatedResponse[RequestResponse]:
    items, total = await get_my_requests(db, user.id, page, size)
    return PaginatedResponse(
        items=items,
        total=total,
        page=page,
        size=size,
        pages=math.ceil(total / size) if total else 0,
    )


@router.get("/{request_id}", response_model=RequestResponse)
async def get_request(
    request_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> RequestResponse:
    return await get_request_by_id(db, request_id)


@router.post("/{request_id}/photos", response_model=RequestResponse, status_code=201)
async def upload_photo(
    request_id: UUID,
    file: UploadFile,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> RequestResponse:
    file_data = await file.read()
    return await upload_request_photo(
        db,
        request_id,
        user,
        file_data,
        file.filename or "upload.bin",
        file.content_type or "application/octet-stream",
    )


@router.post(
    "/{request_id}/match", response_model=list[MatchResponse], status_code=200
)
async def trigger_matching(
    request_id: UUID,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> list[MatchResponse]:
    return await find_matches(db, request_id, user)


@router.get("/{request_id}/matches", response_model=list[MatchResponse])
async def list_matches(
    request_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> list[MatchResponse]:
    return await get_matches(db, request_id)


@router.post("/negotiations", response_model=NegotiationResponse, status_code=201)
async def start_negotiation(
    data: NegotiationCreateInput,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> NegotiationResponse:
    return await create_negotiation(db, user, data)


@router.put("/negotiations/{negotiation_id}", response_model=NegotiationResponse)
async def respond_negotiation(
    negotiation_id: UUID,
    data: NegotiationRespondInput,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> NegotiationResponse:
    return await respond_to_negotiation(db, negotiation_id, user, data)
