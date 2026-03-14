import logging
from typing import Any

from shared.database import async_session_factory
from shared.events.kafka import KafkaConsumer

from .service import create_notification, handle_event
from .models import NotificationChannel

logger = logging.getLogger(__name__)

TOPICS = [
    "user-events",
    "trip-events",
    "request-events",
    "escrow-events",
    "handoff-events",
    "rating-events",
]


async def _handle_with_session(event_data: dict[str, Any]) -> None:
    """Wrap handle_event with its own DB session so the consumer is self-contained."""
    async with async_session_factory() as session:
        try:
            await handle_event(session, event_data)
            await session.commit()
        except Exception:
            await session.rollback()
            logger.exception("Failed to process event: %s", event_data.get("event_type"))


# ---------------------------------------------------------------------------
# Per-event-type handlers
# ---------------------------------------------------------------------------

async def on_user_registered(event_data: dict[str, Any]) -> None:
    """Welcome notification for new users."""
    event_data.setdefault("context", {}).setdefault("event", "registration")
    await _handle_with_session(event_data)


async def on_trip_created(event_data: dict[str, Any]) -> None:
    """Notify the traveler that their trip was published."""
    await _handle_with_session(event_data)


async def on_trip_status_changed(event_data: dict[str, Any]) -> None:
    """Notify the traveler that their trip status changed."""
    await _handle_with_session(event_data)


async def on_request_matched(event_data: dict[str, Any]) -> None:
    """Notify both shopper and traveler that a request was matched."""
    async with async_session_factory() as session:
        try:
            await handle_event(session, event_data)

            traveler_id = event_data.get("traveler_id")
            if traveler_id:
                traveler_event = {
                    **event_data,
                    "user_id": traveler_id,
                    "event_type": "request.matched",
                    "context": {
                        **event_data.get("context", {}),
                        "role": "traveler",
                    },
                }
                await handle_event(session, traveler_event)

            await session.commit()
        except Exception:
            await session.rollback()
            logger.exception("Failed to process request.matched event")


async def on_escrow_locked(event_data: dict[str, Any]) -> None:
    """Notify the user that funds have been locked in escrow."""
    await _handle_with_session(event_data)


async def on_escrow_released(event_data: dict[str, Any]) -> None:
    """Notify the traveler that escrow funds were released to them."""
    await _handle_with_session(event_data)


async def on_handoff_completed(event_data: dict[str, Any]) -> None:
    """Notify both parties that the handoff was completed."""
    async with async_session_factory() as session:
        try:
            await handle_event(session, event_data)

            other_party_id = event_data.get("other_party_id")
            if other_party_id:
                other_event = {
                    **event_data,
                    "user_id": other_party_id,
                }
                await handle_event(session, other_event)

            await session.commit()
        except Exception:
            await session.rollback()
            logger.exception("Failed to process handoff.completed event")


async def on_rating_submitted(event_data: dict[str, Any]) -> None:
    """Notify the user that they received a new rating."""
    rated_user_id = event_data.get("rated_user_id")
    if rated_user_id:
        event_data = {**event_data, "user_id": rated_user_id}
    await _handle_with_session(event_data)


# ---------------------------------------------------------------------------
# Consumer setup
# ---------------------------------------------------------------------------

def setup_consumer() -> list[KafkaConsumer]:
    """
    Create KafkaConsumer instances for all notification-relevant topics,
    register event handlers, and return the consumers (caller starts them).
    """
    consumers: list[KafkaConsumer] = []

    for topic in TOPICS:
        consumer = KafkaConsumer(topic=topic, group_id="notification-service")

        if topic == "user-events":
            consumer.on("user.registered", on_user_registered)

        elif topic == "trip-events":
            consumer.on("trip.created", on_trip_created)
            consumer.on("trip.status_changed", on_trip_status_changed)

        elif topic == "request-events":
            consumer.on("request.matched", on_request_matched)

        elif topic == "escrow-events":
            consumer.on("escrow.locked", on_escrow_locked)
            consumer.on("escrow.released", on_escrow_released)

        elif topic == "handoff-events":
            consumer.on("handoff.completed", on_handoff_completed)

        elif topic == "rating-events":
            consumer.on("rating.submitted", on_rating_submitted)

        consumers.append(consumer)

    return consumers


async def start_consumers() -> list[KafkaConsumer]:
    """Convenience: setup, start, and begin consuming on all consumers."""
    import asyncio

    consumers = setup_consumer()
    for c in consumers:
        await c.start()
    for c in consumers:
        asyncio.create_task(c.consume())
    logger.info("Notification consumers started for topics: %s", TOPICS)
    return consumers
