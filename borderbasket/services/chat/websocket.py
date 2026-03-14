import json
import logging
from uuid import UUID

from fastapi import WebSocket, WebSocketDisconnect
from sqlalchemy.ext.asyncio import AsyncSession

from services.chat.filter import ContentFilter
from services.chat.service import is_chat_suspended, send_message
from shared.database import async_session_factory
from shared.security import decode_token

logger = logging.getLogger(__name__)

content_filter = ContentFilter()


class ConnectionManager:
    def __init__(self) -> None:
        self._rooms: dict[UUID, dict[UUID, WebSocket]] = {}

    async def connect(self, websocket: WebSocket, room_id: UUID, user_id: UUID) -> None:
        await websocket.accept()
        if room_id not in self._rooms:
            self._rooms[room_id] = {}
        self._rooms[room_id][user_id] = websocket

    def disconnect(self, room_id: UUID, user_id: UUID) -> None:
        room = self._rooms.get(room_id)
        if room:
            room.pop(user_id, None)
            if not room:
                del self._rooms[room_id]

    async def broadcast_to_room(self, room_id: UUID, message_data: dict) -> None:
        room = self._rooms.get(room_id)
        if not room:
            return
        payload = json.dumps(message_data, default=str)
        stale: list[UUID] = []
        for uid, ws in room.items():
            try:
                await ws.send_text(payload)
            except Exception:
                stale.append(uid)
        for uid in stale:
            room.pop(uid, None)


manager = ConnectionManager()


async def _authenticate_ws(websocket: WebSocket) -> UUID | None:
    token = websocket.query_params.get("token")
    if not token:
        return None
    try:
        payload = decode_token(token)
        if payload.get("type") != "access":
            return None
        return UUID(payload["sub"])
    except (ValueError, KeyError):
        return None


async def websocket_endpoint(websocket: WebSocket, room_id: UUID) -> None:
    user_id = await _authenticate_ws(websocket)
    if user_id is None:
        await websocket.close(code=4001, reason="Authentication failed")
        return

    await manager.connect(websocket, room_id, user_id)
    try:
        while True:
            raw = await websocket.receive_text()
            try:
                data = json.loads(raw)
            except json.JSONDecodeError:
                await websocket.send_text(
                    json.dumps({"type": "error", "data": {"detail": "Invalid JSON"}})
                )
                continue

            msg_type = data.get("type", "message")
            content = data.get("content", "")

            if msg_type == "message" and content:
                async with async_session_factory() as db:
                    try:
                        suspended = await is_chat_suspended(db, room_id)
                        if suspended:
                            await websocket.send_text(
                                json.dumps({
                                    "type": "error",
                                    "data": {"detail": "Chat is currently suspended"},
                                })
                            )
                            continue

                        msg = await send_message(
                            db=db,
                            room_id=room_id,
                            sender_id=user_id,
                            content=content,
                            message_type=data.get("message_type", "TEXT"),
                        )
                        await db.commit()

                        broadcast_data = {
                            "type": "new_message",
                            "data": {
                                "id": str(msg.id),
                                "room_id": str(msg.room_id),
                                "sender_id": str(msg.sender_id),
                                "content": msg.content,
                                "is_filtered": msg.is_filtered,
                                "message_type": msg.message_type.value if hasattr(msg.message_type, "value") else msg.message_type,
                                "created_at": str(msg.created_at),
                            },
                        }
                        await manager.broadcast_to_room(room_id, broadcast_data)
                    except Exception:
                        await db.rollback()
                        logger.exception("Error processing WS message in room %s", room_id)
                        await websocket.send_text(
                            json.dumps({"type": "error", "data": {"detail": "Failed to process message"}})
                        )

            elif msg_type == "ping":
                await websocket.send_text(json.dumps({"type": "pong", "data": {}}))

    except WebSocketDisconnect:
        pass
    finally:
        manager.disconnect(room_id, user_id)
