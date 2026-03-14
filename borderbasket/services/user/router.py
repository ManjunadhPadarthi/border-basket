from uuid import UUID

from fastapi import APIRouter, Depends, Form, HTTPException, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from services.user.dependencies import get_current_user
from services.user.models import DocumentType, User
from services.user.schemas import (
    DocumentResponse,
    KYCStatusResponse,
    LoginRequest,
    RefreshRequest,
    RegisterRequest,
    Setup2FAResponse,
    TokenResponse,
    TrustScoreResponse,
    UserResponse,
    UserUpdateRequest,
    Verify2FARequest,
)
from services.user.service import (
    authenticate,
    get_trust_score_breakdown,
    get_user_by_id,
    refresh_tokens,
    register_user,
    setup_2fa,
    update_user,
    upload_kyc_document,
    verify_2fa,
)
from shared.database import get_db

router = APIRouter()


@router.post("/auth/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
async def register(body: RegisterRequest, db: AsyncSession = Depends(get_db)):
    try:
        user, access_token, refresh_token = await register_user(
            db=db,
            email=body.email,
            password=body.password,
            full_name=body.full_name,
            phone=body.phone,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))

    return TokenResponse(access_token=access_token, refresh_token=refresh_token)


@router.post("/auth/login", response_model=TokenResponse)
async def login(body: LoginRequest, db: AsyncSession = Depends(get_db)):
    try:
        user, access_token, refresh_token = await authenticate(
            db=db, email=body.email, password=body.password
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc))

    return TokenResponse(access_token=access_token, refresh_token=refresh_token)


@router.post("/auth/refresh", response_model=TokenResponse)
async def refresh(body: RefreshRequest, db: AsyncSession = Depends(get_db)):
    try:
        access_token, refresh_token = await refresh_tokens(db=db, refresh_token=body.refresh_token)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc))

    return TokenResponse(access_token=access_token, refresh_token=refresh_token)


@router.get("/me", response_model=UserResponse)
async def get_me(current_user: User = Depends(get_current_user)):
    return current_user


@router.put("/me", response_model=UserResponse)
async def update_me(
    body: UserUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    updated = await update_user(
        db=db,
        user=current_user,
        full_name=body.full_name,
        date_of_birth=body.date_of_birth,
        country=body.country,
    )
    return updated


@router.post("/me/kyc", response_model=DocumentResponse, status_code=status.HTTP_201_CREATED)
async def upload_kyc(
    file: UploadFile,
    document_type: DocumentType = Form(...),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if file.content_type not in ("image/jpeg", "image/png", "application/pdf"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only JPEG, PNG and PDF files are accepted",
        )
    doc = await upload_kyc_document(db=db, user=current_user, file=file, document_type=document_type)
    return doc


@router.get("/me/trust-score", response_model=TrustScoreResponse)
async def get_my_trust_score(current_user: User = Depends(get_current_user)):
    score, tier, factors = get_trust_score_breakdown(current_user)
    return TrustScoreResponse(
        user_id=current_user.id,
        trust_score=score,
        trust_tier=tier,
        factors=factors,
    )


@router.post("/me/2fa/setup", response_model=Setup2FAResponse)
async def setup_two_factor(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if current_user.is_2fa_enabled:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Two-factor authentication is already enabled",
        )
    secret, provisioning_uri = await setup_2fa(db=db, user=current_user)
    return Setup2FAResponse(secret=secret, provisioning_uri=provisioning_uri)


@router.post("/me/2fa/verify", status_code=status.HTTP_200_OK)
async def verify_two_factor(
    body: Verify2FARequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        await verify_2fa(db=db, user=current_user, code=body.code)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    return {"detail": "Two-factor authentication verified successfully"}


@router.get("/{user_id}", response_model=UserResponse)
async def get_user_profile(user_id: UUID, db: AsyncSession = Depends(get_db)):
    user = await get_user_by_id(db, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    return user


@router.get("/{user_id}/trust-score", response_model=TrustScoreResponse)
async def get_user_trust_score(user_id: UUID, db: AsyncSession = Depends(get_db)):
    user = await get_user_by_id(db, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    score, tier, factors = get_trust_score_breakdown(user)
    return TrustScoreResponse(
        user_id=user.id,
        trust_score=score,
        trust_tier=tier,
        factors=factors,
    )
