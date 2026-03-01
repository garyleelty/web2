import asyncio
from typing import Dict, Optional, Callable, Any
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
import heapq
from ..utils.logger import get_logger

logger = get_logger()


class MessagePriority(int, Enum):
    LOW = 3
    NORMAL = 2
    HIGH = 1
    URGENT = 0


class MessageStatus(str, Enum):
    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


@dataclass(order=True)
class Message:
    priority: int
    message_id: str = field(compare=False)
    content: str = field(compare=False)
    platform: str = field(compare=False)
    conversation_id: Optional[str] = field(default=None, compare=False)
    status: MessageStatus = field(default=MessageStatus.PENDING, compare=False)
    created_at: datetime = field(default_factory=datetime.now, compare=False)
    started_at: Optional[datetime] = field(default=None, compare=False)
    completed_at: Optional[datetime] = field(default=None, compare=False)
    result: Optional[str] = field(default=None, compare=False)
    error: Optional[str] = field(default=None, compare=False)
    retry_count: int = field(default=0, compare=False)
    max_retries: int = field(default=3, compare=False)


class MessageQueue:
    def __init__(self):
        self._queue: list = []
        self._messages: Dict[str, Message] = {}
        self._lock: Optional[asyncio.Lock] = None
        self._event: Optional[asyncio.Event] = None
        self._handlers: Dict[str, Callable] = {}

    def _ensure_lock(self) -> asyncio.Lock:
        if self._lock is None:
            self._lock = asyncio.Lock()
        return self._lock

    def _ensure_event(self) -> asyncio.Event:
        if self._event is None:
            self._event = asyncio.Event()
        return self._event

    async def enqueue(
        self,
        content: str,
        platform: str,
        priority: MessagePriority = MessagePriority.NORMAL,
        conversation_id: Optional[str] = None,
    ) -> str:
        import uuid

        message_id = str(uuid.uuid4())
        message = Message(
            priority=priority.value,
            message_id=message_id,
            content=content,
            platform=platform,
            conversation_id=conversation_id,
        )

        async with self._ensure_lock():
            heapq.heappush(self._queue, message)
            self._messages[message_id] = message
            self._ensure_event().set()

        logger.info(f"Message enqueued: {message_id}, platform: {platform}, priority: {priority.name}")
        return message_id

    async def dequeue(self) -> Optional[Message]:
        async with self._ensure_lock():
            if not self._queue:
                self._ensure_event().clear()
                return None

            message = heapq.heappop(self._queue)
            message.status = MessageStatus.PROCESSING
            message.started_at = datetime.now()

            if self._queue:
                self._ensure_event().set()
            else:
                self._ensure_event().clear()

            return message

    async def get_status(self, message_id: str) -> Optional[Dict[str, Any]]:
        async with self._ensure_lock():
            message = self._messages.get(message_id)
            if not message:
                return None

            return {
                "message_id": message.message_id,
                "status": message.status.value,
                "created_at": message.created_at.isoformat(),
                "started_at": message.started_at.isoformat() if message.started_at else None,
                "completed_at": message.completed_at.isoformat() if message.completed_at else None,
                "retry_count": message.retry_count,
            }

    async def get_result(self, message_id: str) -> Optional[Dict[str, Any]]:
        async with self._ensure_lock():
            message = self._messages.get(message_id)
            if not message:
                return None

            return {
                "message_id": message.message_id,
                "status": message.status.value,
                "result": message.result,
                "error": message.error,
                "completed_at": message.completed_at.isoformat() if message.completed_at else None,
            }

    async def mark_completed(self, message_id: str, result: str) -> None:
        async with self._ensure_lock():
            message = self._messages.get(message_id)
            if message:
                message.status = MessageStatus.COMPLETED
                message.result = result
                message.completed_at = datetime.now()
                logger.info(f"Message completed: {message_id}")

    async def mark_failed(self, message_id: str, error: str) -> None:
        async with self._ensure_lock():
            message = self._messages.get(message_id)
            if message:
                message.retry_count += 1
                if message.retry_count < message.max_retries:
                    message.status = MessageStatus.PENDING
                    heapq.heappush(self._queue, message)
                    self._ensure_event().set()
                    logger.warning(f"Message failed, requeued: {message_id}, retry: {message.retry_count}")
                else:
                    message.status = MessageStatus.FAILED
                    message.error = error
                    message.completed_at = datetime.now()
                    logger.error(f"Message failed permanently: {message_id}, error: {error}")

    async def wait_for_message(self, timeout: float = 30.0) -> Optional[Message]:
        try:
            event = self._ensure_event()
            if event.is_set():
                return await self.dequeue()

            await asyncio.wait_for(event.wait(), timeout=timeout)
            return await self.dequeue()
        except asyncio.TimeoutError:
            return None

    async def get_next_message(self) -> Optional[Message]:
        if self._queue:
            return await self.dequeue()
        return None

    @property
    def size(self) -> int:
        return len(self._queue)

    @property
    def total_messages(self) -> int:
        return len(self._messages)
