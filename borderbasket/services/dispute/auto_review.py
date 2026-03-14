import logging

from .models import (
    Dispute,
    DisputeEvidence,
    DisputeEvidenceType,
    DisputeReason,
    DisputeResolution,
)

logger = logging.getLogger(__name__)


def _has_evidence_type(
    evidence_list: list[DisputeEvidence], etype: DisputeEvidenceType
) -> bool:
    return any(e.evidence_type == etype for e in evidence_list)


async def auto_review_dispute(
    dispute: Dispute, evidence_list: list[DisputeEvidence]
) -> tuple[bool, str, str | None]:
    """Attempt rule-based auto-resolution of a dispute.

    Returns (can_auto_resolve, suggested_resolution_or_status, reason).
    When can_auto_resolve is False the suggested value is "HUMAN_REVIEW".
    """
    reason = dispute.reason

    if reason == DisputeReason.TRAVELER_NO_SHOW:
        has_gps = _has_evidence_type(evidence_list, DisputeEvidenceType.GPS_PROOF)
        if not has_gps:
            return (
                True,
                DisputeResolution.FULL_REFUND.value,
                "Traveler no-show with no GPS evidence of presence; auto full refund.",
            )
        return (
            False,
            "HUMAN_REVIEW",
            "Traveler no-show but GPS logs exist; needs human review.",
        )

    if reason == DisputeReason.REQUESTER_NO_SHOW:
        has_gps = _has_evidence_type(evidence_list, DisputeEvidenceType.GPS_PROOF)
        if has_gps:
            return (
                True,
                DisputeResolution.RELEASE_TO_TRAVELER.value,
                "Requester no-show with GPS proof of traveler presence; release to traveler.",
            )
        return (
            False,
            "HUMAN_REVIEW",
            "Requester no-show but no GPS proof of traveler presence; needs human review.",
        )

    if reason == DisputeReason.ITEM_NOT_RECEIVED:
        has_handoff_photo = _has_evidence_type(
            evidence_list, DisputeEvidenceType.HANDOFF_PHOTO
        )
        has_qr_scan = _has_evidence_type(
            evidence_list, DisputeEvidenceType.QR_SCAN_LOG
        )
        handoff_confirmed = has_handoff_photo or has_qr_scan
        if handoff_confirmed:
            return (
                True,
                DisputeResolution.NO_ACTION.value,
                "Item not received claim but handoff was confirmed in system; likely fraud.",
            )
        return (
            True,
            DisputeResolution.FULL_REFUND.value,
            "Item not received and no handoff confirmation found; auto full refund.",
        )

    if reason == DisputeReason.DAMAGED_ITEM:
        has_handoff_photo = _has_evidence_type(
            evidence_list, DisputeEvidenceType.HANDOFF_PHOTO
        )
        if has_handoff_photo:
            return (
                False,
                "HUMAN_REVIEW",
                "Damaged item with handoff photos; requires human inspection.",
            )
        return (
            False,
            "HUMAN_REVIEW",
            "Damaged item claim without handoff photos; needs human review.",
        )

    if reason == DisputeReason.WRONG_ITEM:
        has_receipt = _has_evidence_type(evidence_list, DisputeEvidenceType.RECEIPT)
        if has_receipt:
            return (
                True,
                DisputeResolution.FULL_REFUND.value,
                "Wrong item with receipt evidence showing different item; auto full refund.",
            )
        return (
            False,
            "HUMAN_REVIEW",
            "Wrong item claim but no receipt evidence; needs human review.",
        )

    if reason == DisputeReason.CUSTOMS_SEIZED:
        return (
            False,
            "HUMAN_REVIEW",
            "Customs seizure always requires human review.",
        )

    return (
        False,
        "HUMAN_REVIEW",
        "Unrecognised dispute reason; escalating to human review.",
    )
