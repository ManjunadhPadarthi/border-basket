import json
import logging
from collections.abc import Callable
from typing import Any

from aiokafka import AIOKafkaConsumer, AIOKafkaProducer
from pydantic import BaseModel

from shared.config import get_settings

logger = logging.getLogger(__name__)

_producer: "KafkaProducer | None" = None
_kafka_available: bool | None = None


class KafkaProducer:
    def __init__(self) -> None:
        self._producer: AIOKafkaProducer | None = None

    async def start(self) -> None:
        self._producer = AIOKafkaProducer(
            bootstrap_servers=get_settings().KAFKA_BOOTSTRAP_SERVERS,
            value_serializer=lambda v: json.dumps(v, default=str).encode(),
        )
        await self._producer.start()

    async def stop(self) -> None:
        if self._producer:
            await self._producer.stop()

    async def publish(self, topic: str, event: BaseModel) -> None:
        if not self._producer:
            logger.warning("Kafka producer not started, skipping event: %s", topic)
            return
        try:
            await self._producer.send_and_wait(topic, event.model_dump())
        except Exception:
            logger.exception("Failed to publish event to %s", topic)


class KafkaConsumer:
    def __init__(self, topic: str, group_id: str) -> None:
        self.topic = topic
        self.group_id = group_id
        self._consumer: AIOKafkaConsumer | None = None
        self._handlers: dict[str, Callable] = {}

    def on(self, event_type: str, handler: Callable) -> None:
        self._handlers[event_type] = handler

    async def start(self) -> None:
        self._consumer = AIOKafkaConsumer(
            self.topic,
            bootstrap_servers=get_settings().KAFKA_BOOTSTRAP_SERVERS,
            group_id=self.group_id,
            value_deserializer=lambda v: json.loads(v.decode()),
        )
        await self._consumer.start()

    async def stop(self) -> None:
        if self._consumer:
            await self._consumer.stop()

    async def consume(self) -> None:
        if not self._consumer:
            return
        async for msg in self._consumer:
            data: dict[str, Any] = msg.value
            event_type = data.get("event_type", "")
            handler = self._handlers.get(event_type)
            if handler:
                try:
                    await handler(data)
                except Exception:
                    logger.exception("Error handling event %s", event_type)


class _NoOpProducer:
    """Stub producer when Kafka is unavailable."""

    async def publish(self, topic: str, event: BaseModel) -> None:
        logger.debug("Kafka unavailable — dropped event on %s", topic)


_noop = _NoOpProducer()


async def init_producer() -> KafkaProducer | None:
    """Initialize the global producer. Call once at startup."""
    global _producer, _kafka_available
    p = KafkaProducer()
    try:
        await p.start()
        _producer = p
        _kafka_available = True
        return p
    except Exception:
        logger.warning("Kafka not available — events will be skipped")
        _kafka_available = False
        return None


async def get_producer() -> KafkaProducer | _NoOpProducer:
    """Return the global producer (or a no-op stub if Kafka is down)."""
    if _producer is not None:
        return _producer
    if _kafka_available is False:
        return _noop
    # First call outside lifespan — try once
    result = await init_producer()
    return result if result else _noop
