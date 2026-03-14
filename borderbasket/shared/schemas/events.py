"""Kafka event schemas shared across services."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel


class BaseEvent(BaseModel):
    event_type: str
    timestamp: datetime
    source_service: str


class UserRegisteredEvent(BaseEvent):
    event_type: str = "user.registered"
    source_service: str = "user"
    user_id: UUID
    email: str


class UserVerifiedEvent(BaseEvent):
    event_type: str = "user.verified"
    source_service: str = "user"
    user_id: UUID
    kyc_status: str


class TrustScoreChangedEvent(BaseEvent):
    event_type: str = "user.trust_score_changed"
    source_service: str = "user"
    user_id: UUID
    old_score: int
    new_score: int
    tier: str


class TripCreatedEvent(BaseEvent):
    event_type: str = "trip.created"
    source_service: str = "trip"
    trip_id: UUID
    traveler_id: UUID
    origin_city: str
    destination_city: str
    travel_date: datetime


class TripStatusChangedEvent(BaseEvent):
    event_type: str = "trip.status_changed"
    source_service: str = "trip"
    trip_id: UUID
    old_status: str
    new_status: str


class RequestMatchedEvent(BaseEvent):
    event_type: str = "request.matched"
    source_service: str = "request"
    request_id: UUID
    trip_id: UUID
    requester_id: UUID
    traveler_id: UUID


class EscrowLockedEvent(BaseEvent):
    event_type: str = "escrow.locked"
    source_service: str = "escrow"
    escrow_id: UUID
    transaction_id: UUID
    amount_cents: int
    currency: str


class EscrowReleasedEvent(BaseEvent):
    event_type: str = "escrow.released"
    source_service: str = "escrow"
    escrow_id: UUID
    transaction_id: UUID


class HandoffCompletedEvent(BaseEvent):
    event_type: str = "handoff.completed"
    source_service: str = "handoff"
    handoff_id: UUID
    transaction_id: UUID
    requester_id: UUID
    traveler_id: UUID


class DisputeFiledEvent(BaseEvent):
    event_type: str = "dispute.filed"
    source_service: str = "handoff"
    handoff_id: UUID
    transaction_id: UUID
    filed_by: UUID
    reason: str


class RatingSubmittedEvent(BaseEvent):
    event_type: str = "rating.submitted"
    source_service: str = "rating"
    rating_id: UUID
    reviewer_id: UUID
    reviewee_id: UUID
    stars: int


# ── Phase 2 Events ──


class FlightVerifiedEvent(BaseEvent):
    event_type: str = "verification.flight_verified"
    source_service: str = "verification"
    trip_id: UUID
    traveler_id: UUID
    pnr: str
    flight_number: str
    verified: bool


class ReceiptVerifiedEvent(BaseEvent):
    event_type: str = "verification.receipt_verified"
    source_service: str = "verification"
    request_id: UUID
    traveler_id: UUID
    verified: bool


class ChatViolationEvent(BaseEvent):
    event_type: str = "chat.violation"
    source_service: str = "chat"
    user_id: UUID
    violation_count: int
    action_taken: str


class DisputeResolvedEvent(BaseEvent):
    event_type: str = "dispute.resolved"
    source_service: str = "dispute"
    dispute_id: UUID
    transaction_id: UUID
    resolution: str
    refund_amount_cents: int | None = None


# ── Phase 3 Events ──


class AgentAssignedEvent(BaseEvent):
    event_type: str = "agent.assigned"
    source_service: str = "delivery_agent"
    agent_id: UUID
    transaction_id: UUID
    trip_id: UUID


class AgentInspectionEvent(BaseEvent):
    event_type: str = "agent.inspection"
    source_service: str = "delivery_agent"
    agent_id: UUID
    transaction_id: UUID
    accepted: bool
    rejection_reason: str | None = None


class AgentDeliveryCompletedEvent(BaseEvent):
    event_type: str = "agent.delivery_completed"
    source_service: str = "delivery_agent"
    agent_id: UUID
    transaction_id: UUID
    requester_id: UUID


class ChargebackOpenedEvent(BaseEvent):
    event_type: str = "chargeback.opened"
    source_service: str = "chargeback"
    chargeback_id: UUID
    transaction_id: UUID
    amount_cents: int
    reason_code: str


class ChargebackResolvedEvent(BaseEvent):
    event_type: str = "chargeback.resolved"
    source_service: str = "chargeback"
    chargeback_id: UUID
    transaction_id: UUID
    won: bool


class FraudAlertEvent(BaseEvent):
    event_type: str = "fraud.alert"
    source_service: str = "fraud"
    user_id: UUID
    alert_type: str
    risk_score: float
    details: str


# ── Phase 4 Events ──


class InsuranceClaimEvent(BaseEvent):
    event_type: str = "insurance.claim_filed"
    source_service: str = "insurance"
    claim_id: UUID
    policy_id: UUID
    transaction_id: UUID
    amount_cents: int


class LoanIssuedEvent(BaseEvent):
    event_type: str = "finance.loan_issued"
    source_service: str = "finance"
    loan_id: UUID
    user_id: UUID
    amount_cents: int
    escrow_id: UUID


class LoanRepaidEvent(BaseEvent):
    event_type: str = "finance.loan_repaid"
    source_service: str = "finance"
    loan_id: UUID
    user_id: UUID


class CorporateAccountCreatedEvent(BaseEvent):
    event_type: str = "b2b.account_created"
    source_service: str = "b2b"
    company_id: UUID
    company_name: str


class SupportTicketEvent(BaseEvent):
    event_type: str = "support.ticket_created"
    source_service: str = "support"
    ticket_id: UUID
    user_id: UUID
    category: str
    priority: str


class FeatureFlagChangedEvent(BaseEvent):
    event_type: str = "admin.feature_flag_changed"
    source_service: str = "admin"
    flag_name: str
    enabled: bool
    changed_by: UUID
