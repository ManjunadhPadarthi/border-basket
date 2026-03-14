import json
import logging
import math
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from shared.config import get_settings

from .models import (
    Notification,
    NotificationChannel,
    NotificationPreference,
    NotificationStatus,
    NotificationTemplate,
)

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# External channel dispatchers
# ---------------------------------------------------------------------------

async def send_push_notification(user_id: UUID, title: str, body: str) -> bool:
    settings = get_settings()
    creds_raw = settings.FIREBASE_CREDENTIALS_JSON
    if not creds_raw or creds_raw == "{}":
        logger.warning("Firebase credentials not configured – skipping push for user %s", user_id)
        return False

    try:
        import firebase_admin  # noqa: F811
        from firebase_admin import credentials, messaging

        if not firebase_admin._apps:
            cred = credentials.Certificate(json.loads(creds_raw))
            firebase_admin.initialize_app(cred)

        message = messaging.Message(
            notification=messaging.Notification(title=title, body=body),
            topic=str(user_id),
        )
        response = messaging.send(message)
        logger.info("FCM push sent: %s", response)
        return True
    except Exception:
        logger.exception("Failed to send push notification to user %s", user_id)
        return False


async def send_sms(phone: str, body: str) -> bool:
    settings = get_settings()
    if not settings.TWILIO_ACCOUNT_SID or not settings.TWILIO_AUTH_TOKEN:
        logger.warning("Twilio credentials not configured – skipping SMS to %s", phone)
        return False

    try:
        from twilio.rest import Client

        client = Client(settings.TWILIO_ACCOUNT_SID, settings.TWILIO_AUTH_TOKEN)
        message = client.messages.create(
            body=body,
            from_=settings.TWILIO_PHONE_NUMBER,
            to=phone,
        )
        logger.info("SMS sent via Twilio SID=%s", message.sid)
        return True
    except Exception:
        logger.exception("Failed to send SMS to %s", phone)
        return False


async def send_email(to_email: str, subject: str, body: str) -> bool:
    settings = get_settings()
    if not settings.SENDGRID_API_KEY:
        logger.warning("SendGrid API key not configured – skipping email to %s", to_email)
        return False

    try:
        from sendgrid import SendGridAPIClient
        from sendgrid.helpers.mail import Mail

        message = Mail(
            from_email=settings.SENDGRID_FROM_EMAIL,
            to_emails=to_email,
            subject=subject,
            plain_text_content=body,
        )
        sg = SendGridAPIClient(settings.SENDGRID_API_KEY)
        response = sg.send(message)
        logger.info("Email sent via SendGrid status=%s", response.status_code)
        return True
    except Exception:
        logger.exception("Failed to send email to %s", to_email)
        return False


# ---------------------------------------------------------------------------
# Core notification operations
# ---------------------------------------------------------------------------

async def dispatch_notification(notification: Notification) -> bool:
    """Route a notification to the correct channel handler."""
    channel = notification.channel
    if channel == NotificationChannel.PUSH:
        return await send_push_notification(notification.user_id, notification.title, notification.body)
    elif channel == NotificationChannel.SMS:
        return await send_sms(notification.metadata_.get("phone", "") if notification.metadata_ else "", notification.body)
    elif channel == NotificationChannel.EMAIL:
        return await send_email(
            notification.metadata_.get("email", "") if notification.metadata_ else "",
            notification.title,
            notification.body,
        )
    logger.warning("Unknown notification channel: %s", channel)
    return False


async def create_notification(
    db: AsyncSession,
    user_id: UUID,
    event_type: str,
    title: str,
    body: str,
    reference_id: UUID | None,
    channel: NotificationChannel,
    metadata: dict | None = None,
) -> Notification:
    notification = Notification(
        user_id=user_id,
        event_type=event_type,
        title=title,
        body=body,
        reference_id=reference_id,
        channel=channel,
        status=NotificationStatus.PENDING,
        metadata_=metadata,
    )
    db.add(notification)
    await db.flush()

    success = await dispatch_notification(notification)
    notification.status = NotificationStatus.SENT if success else NotificationStatus.FAILED
    await db.flush()

    return notification


async def get_user_notifications(
    db: AsyncSession, user_id: UUID, page: int, size: int
) -> dict:
    count_q = select(func.count()).select_from(Notification).where(Notification.user_id == user_id)
    total = (await db.execute(count_q)).scalar() or 0

    rows_q = (
        select(Notification)
        .where(Notification.user_id == user_id)
        .order_by(Notification.created_at.desc())
        .offset((page - 1) * size)
        .limit(size)
    )
    rows = (await db.execute(rows_q)).scalars().all()

    return {
        "items": rows,
        "total": total,
        "page": page,
        "size": size,
        "pages": math.ceil(total / size) if size else 0,
    }


async def mark_notifications_read(
    db: AsyncSession, user_id: UUID, notification_ids: list[UUID]
) -> int:
    stmt = (
        update(Notification)
        .where(Notification.user_id == user_id, Notification.id.in_(notification_ids))
        .values(status=NotificationStatus.READ)
    )
    result = await db.execute(stmt)
    await db.flush()
    return result.rowcount  # type: ignore[return-value]


# ---------------------------------------------------------------------------
# Preferences
# ---------------------------------------------------------------------------

async def get_preferences(db: AsyncSession, user_id: UUID) -> list[NotificationPreference]:
    q = select(NotificationPreference).where(NotificationPreference.user_id == user_id)
    return list((await db.execute(q)).scalars().all())


async def update_preferences(
    db: AsyncSession,
    user_id: UUID,
    event_type: str,
    updates: dict,
) -> NotificationPreference:
    q = select(NotificationPreference).where(
        NotificationPreference.user_id == user_id,
        NotificationPreference.event_type == event_type,
    )
    pref = (await db.execute(q)).scalar_one_or_none()

    if pref is None:
        pref = NotificationPreference(user_id=user_id, event_type=event_type)
        db.add(pref)

    for field, value in updates.items():
        if value is not None and hasattr(pref, field):
            setattr(pref, field, value)

    await db.flush()
    await db.refresh(pref)
    return pref


# ---------------------------------------------------------------------------
# Template helpers
# ---------------------------------------------------------------------------

async def get_template(db: AsyncSession, event_type: str) -> NotificationTemplate | None:
    q = select(NotificationTemplate).where(NotificationTemplate.event_type == event_type)
    return (await db.execute(q)).scalar_one_or_none()


def render_template(template: NotificationTemplate, context: dict) -> tuple[str, str]:
    """Render title and body from a template with safe formatting."""
    try:
        title = template.title_template.format(**context)
    except (KeyError, IndexError):
        title = template.title_template

    try:
        body = template.body_template.format(**context)
    except (KeyError, IndexError):
        body = template.body_template

    return title, body


# ---------------------------------------------------------------------------
# Generic event handler
# ---------------------------------------------------------------------------

async def handle_event(db: AsyncSession, event_data: dict) -> list[Notification]:
    """
    Generic handler that maps an event to a notification template, checks user
    preferences, and creates+sends notifications for the appropriate channels.
    """
    event_type: str = event_data.get("event_type", "")
    user_id_raw = event_data.get("user_id")
    if not event_type or not user_id_raw:
        logger.warning("Event missing event_type or user_id: %s", event_data)
        return []

    user_id = UUID(str(user_id_raw))
    reference_id_raw = event_data.get("reference_id")
    reference_id = UUID(str(reference_id_raw)) if reference_id_raw else None

    template = await get_template(db, event_type)
    if template is None:
        logger.info("No template for event_type=%s, using defaults", event_type)
        title = event_type.replace(".", " ").title()
        body = f"Event: {event_type}"
        channels = [NotificationChannel.PUSH]
    else:
        context = event_data.get("context", {})
        title, body = render_template(template, context)
        channels = [NotificationChannel(ch) for ch in template.channels]

    prefs_q = select(NotificationPreference).where(
        NotificationPreference.user_id == user_id,
        NotificationPreference.event_type == event_type,
    )
    pref = (await db.execute(prefs_q)).scalar_one_or_none()

    enabled_channels: list[NotificationChannel] = []
    for ch in channels:
        if pref is None:
            enabled_channels.append(ch)
            continue
        if ch == NotificationChannel.PUSH and pref.push_enabled:
            enabled_channels.append(ch)
        elif ch == NotificationChannel.SMS and pref.sms_enabled:
            enabled_channels.append(ch)
        elif ch == NotificationChannel.EMAIL and pref.email_enabled:
            enabled_channels.append(ch)

    metadata = {
        "phone": event_data.get("phone", ""),
        "email": event_data.get("email", ""),
    }

    notifications: list[Notification] = []
    for ch in enabled_channels:
        n = await create_notification(
            db=db,
            user_id=user_id,
            event_type=event_type,
            title=title,
            body=body,
            reference_id=reference_id,
            channel=ch,
            metadata=metadata,
        )
        notifications.append(n)

    return notifications
