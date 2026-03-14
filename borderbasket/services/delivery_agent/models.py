import enum
import uuid

from sqlalchemy import (
    Boolean,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column

from shared.models.base import UUID, Base, TimestampMixin


class BackgroundCheckStatus(str, enum.Enum):
    PENDING = "PENDING"
    PASSED = "PASSED"
    FAILED = "FAILED"


class AgentKYCStatus(str, enum.Enum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class HandoffMode(str, enum.Enum):
    AIRPORT = "AIRPORT"
    ADDRESS = "ADDRESS"


class AssignmentStatus(str, enum.Enum):
    ASSIGNED = "ASSIGNED"
    EN_ROUTE_TO_TRAVELER = "EN_ROUTE_TO_TRAVELER"
    WITH_TRAVELER = "WITH_TRAVELER"
    INSPECTING = "INSPECTING"
    ACCEPTED = "ACCEPTED"
    REJECTED = "REJECTED"
    DELIVERING = "DELIVERING"
    DELIVERED = "DELIVERED"
    CANCELLED = "CANCELLED"


class AuctionStatus(str, enum.Enum):
    ACTIVE = "ACTIVE"
    SOLD = "SOLD"
    EXPIRED = "EXPIRED"
    CANCELLED = "CANCELLED"


class DeliveryAgent(Base, TimestampMixin):
    __tablename__ = "delivery_agents"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(), ForeignKey("users.id"), nullable=False, unique=True, index=True
    )
    government_id_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    selfie_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    driving_licence_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    vehicle_registration_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    vehicle_type: Mapped[str | None] = mapped_column(String(100), nullable=True)
    insurance_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    background_check_status: Mapped[BackgroundCheckStatus] = mapped_column(
        Enum(BackgroundCheckStatus, name="bg_check_status_enum", create_constraint=True),
        default=BackgroundCheckStatus.PENDING,
        server_default=BackgroundCheckStatus.PENDING.value,
    )
    training_completed: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false"
    )
    kyc_status: Mapped[AgentKYCStatus] = mapped_column(
        Enum(AgentKYCStatus, name="agent_kyc_status_enum", create_constraint=True),
        default=AgentKYCStatus.PENDING,
        server_default=AgentKYCStatus.PENDING.value,
    )
    is_available: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default="true"
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default="true"
    )
    average_rating: Mapped[float] = mapped_column(Float, default=5.0, server_default="5.0")
    total_deliveries: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    current_city: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)


class AgentAssignment(Base, TimestampMixin):
    __tablename__ = "agent_assignments"

    agent_id: Mapped[uuid.UUID] = mapped_column(
        UUID(), ForeignKey("delivery_agents.id"), nullable=False, index=True
    )
    transaction_id: Mapped[uuid.UUID] = mapped_column(UUID(), nullable=False, index=True)
    trip_id: Mapped[uuid.UUID] = mapped_column(
        UUID(), ForeignKey("trips.id"), nullable=False, index=True
    )
    handoff_mode: Mapped[HandoffMode] = mapped_column(
        Enum(HandoffMode, name="handoff_mode_enum", create_constraint=True),
        default=HandoffMode.AIRPORT,
    )
    status: Mapped[AssignmentStatus] = mapped_column(
        Enum(AssignmentStatus, name="assignment_status_enum", create_constraint=True),
        default=AssignmentStatus.ASSIGNED,
        index=True,
    )
    otp_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    otp_expires_at: Mapped[None] = mapped_column(DateTime(timezone=True), nullable=True)
    otp_attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    traveler_handoff_at: Mapped[None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    delivery_confirmed_at: Mapped[None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    encrypted_address: Mapped[str | None] = mapped_column(Text, nullable=True)
    address_revealed_at: Mapped[None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class AgentInspection(Base, TimestampMixin):
    __tablename__ = "agent_inspections"

    assignment_id: Mapped[uuid.UUID] = mapped_column(
        UUID(), ForeignKey("agent_assignments.id"), nullable=False, index=True
    )
    agent_id: Mapped[uuid.UUID] = mapped_column(
        UUID(), ForeignKey("delivery_agents.id"), nullable=False, index=True
    )
    photo_keys: Mapped[list | None] = mapped_column(JSON, nullable=True)
    identity_check: Mapped[bool] = mapped_column(Boolean, default=False)
    brand_check: Mapped[bool] = mapped_column(Boolean, default=False)
    condition_check: Mapped[bool] = mapped_column(Boolean, default=False)
    quantity_check: Mapped[bool] = mapped_column(Boolean, default=False)
    packaging_check: Mapped[bool] = mapped_column(Boolean, default=False)
    value_check: Mapped[bool] = mapped_column(Boolean, default=False)
    accepted: Mapped[bool] = mapped_column(Boolean, nullable=False)
    rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class RejectionAuction(Base, TimestampMixin):
    __tablename__ = "rejection_auctions"

    assignment_id: Mapped[uuid.UUID] = mapped_column(
        UUID(), ForeignKey("agent_assignments.id"), nullable=False, index=True
    )
    item_description: Mapped[str] = mapped_column(Text, nullable=False)
    starting_price_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    current_bid_cents: Mapped[int | None] = mapped_column(Integer, nullable=True)
    highest_bidder_id: Mapped[uuid.UUID | None] = mapped_column(UUID(), nullable=True)
    status: Mapped[AuctionStatus] = mapped_column(
        Enum(AuctionStatus, name="auction_status_enum", create_constraint=True),
        default=AuctionStatus.ACTIVE,
        server_default=AuctionStatus.ACTIVE.value,
    )
    expires_at: Mapped[None] = mapped_column(DateTime(timezone=True), nullable=False)
    photo_keys: Mapped[list | None] = mapped_column(JSON, nullable=True)
