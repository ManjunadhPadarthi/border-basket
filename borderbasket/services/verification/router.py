import math
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from services.user.dependencies import get_current_user
from services.user.models import User
from services.verification.schemas import (
    FlightVerificationResponse,
    ReceiptVerificationResponse,
)
from services.verification.service import (
    get_pending_reviews,
    get_receipt_by_request,
    get_verification_by_trip,
    verify_flight_ticket,
    verify_receipt,
)
from shared.database import get_db
from shared.schemas.common import PaginatedResponse

router = APIRouter()

ALLOWED_CONTENT_TYPES = {
    "image/jpeg",
    "image/png",
    "image/webp",
    "application/pdf",
}
MAX_FILE_SIZE = 10 * 1024 * 1024  # 10 MB


async def _read_upload(file: UploadFile) -> tuple[bytes, str, str]:
    if file.content_type not in ALLOWED_CONTENT_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported file type: {file.content_type}. Allowed: {', '.join(sorted(ALLOWED_CONTENT_TYPES))}",
        )
    data = await file.read()
    if len(data) > MAX_FILE_SIZE:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"File too large ({len(data)} bytes). Max: {MAX_FILE_SIZE} bytes",
        )
    return data, file.filename or "upload.bin", file.content_type or "application/octet-stream"


@router.post("/flight/{trip_id}", response_model=FlightVerificationResponse)
async def upload_flight_ticket(
    trip_id: UUID,
    file: UploadFile,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> FlightVerificationResponse:
    existing = await get_verification_by_trip(db, trip_id)
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Flight verification already exists for this trip",
        )

    file_bytes, filename, content_type = await _read_upload(file)

    verification = await verify_flight_ticket(
        db=db,
        trip_id=trip_id,
        traveler_id=current_user.id,
        file_bytes=file_bytes,
        filename=filename,
        content_type=content_type,
    )
    return FlightVerificationResponse.model_validate(verification)


@router.get("/flight/{trip_id}", response_model=FlightVerificationResponse)
async def get_flight_verification(
    trip_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> FlightVerificationResponse:
    verification = await get_verification_by_trip(db, trip_id)
    if not verification:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No flight verification found for this trip",
        )
    return FlightVerificationResponse.model_validate(verification)


@router.post("/receipt/{request_id}", response_model=ReceiptVerificationResponse)
async def upload_receipt(
    request_id: UUID,
    file: UploadFile,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ReceiptVerificationResponse:
    file_bytes, filename, content_type = await _read_upload(file)

    verification = await verify_receipt(
        db=db,
        request_id=request_id,
        traveler_id=current_user.id,
        file_bytes=file_bytes,
        filename=filename,
        content_type=content_type,
    )
    return ReceiptVerificationResponse.model_validate(verification)


@router.get("/receipt/{request_id}", response_model=ReceiptVerificationResponse)
async def get_receipt_verification(
    request_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ReceiptVerificationResponse:
    verification = await get_receipt_by_request(db, request_id)
    if not verification:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No receipt verification found for this request",
        )
    return ReceiptVerificationResponse.model_validate(verification)


@router.get("/pending", response_model=PaginatedResponse[FlightVerificationResponse | ReceiptVerificationResponse])
async def list_pending_reviews(
    page: int = 1,
    size: int = 20,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> PaginatedResponse[FlightVerificationResponse | ReceiptVerificationResponse]:
    items, total = await get_pending_reviews(db, page=page, size=size)

    serialized: list[FlightVerificationResponse | ReceiptVerificationResponse] = []
    for item in items:
        if hasattr(item, "trip_id"):
            serialized.append(FlightVerificationResponse.model_validate(item))
        else:
            serialized.append(ReceiptVerificationResponse.model_validate(item))

    return PaginatedResponse(
        items=serialized,
        total=total,
        page=page,
        size=size,
        pages=math.ceil(total / size) if size > 0 else 0,
    )
