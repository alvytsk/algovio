"""Wake-up channel for the SSE streams.

Design note: this bus carries **no data**. It is a notification that "something
about submission X changed"; the stream then re-reads PostgreSQL, which is the
single source of truth.

That is deliberate. If the bus carried the event payload, a dropped Redis
message would mean a lost update and a stream stuck on `running` forever. As a
pure wake-up signal, losing a message only costs latency: the stream's fallback
poll picks the change up on its next tick.
"""

from __future__ import annotations

import asyncio
import logging
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from contextlib import AbstractAsyncContextManager, asynccontextmanager, suppress
from uuid import UUID

import redis.asyncio as redis
from redis.exceptions import RedisError

logger = logging.getLogger(__name__)


def channel_for(submission_id: UUID) -> str:
    return f"algovio:submission:{submission_id}"


class Subscription(ABC):
    """Waits for the next change notification."""

    @abstractmethod
    async def wait(self, timeout_seconds: float) -> bool:
        """Block until notified or ``timeout_seconds`` elapses.

        Returns whether a notification arrived. Callers must treat ``False`` as
        "check anyway", not as "nothing happened".
        """


class ExecutionEventBus(ABC):
    @abstractmethod
    async def publish(self, submission_id: UUID) -> None: ...

    @abstractmethod
    def subscribe(self, submission_id: UUID) -> AbstractAsyncContextManager[Subscription]: ...

    async def close(self) -> None:  # pragma: no cover - overridden where needed
        return None


class _RedisSubscription(Subscription):
    def __init__(self, pubsub: redis.client.PubSub) -> None:
        self._pubsub = pubsub

    async def wait(self, timeout_seconds: float) -> bool:
        try:
            message = await self._pubsub.get_message(
                ignore_subscribe_messages=True, timeout=timeout_seconds
            )
        except RedisError:
            logger.warning("redis subscription failed; falling back to polling", exc_info=True)
            return False
        return message is not None


class RedisEventBus(ExecutionEventBus):
    def __init__(self, url: str) -> None:
        self._client: redis.Redis = redis.from_url(url, decode_responses=True)

    async def publish(self, submission_id: UUID) -> None:
        try:
            await self._client.publish(channel_for(submission_id), "1")
        except RedisError:
            # A missed notification costs latency, not correctness.
            logger.warning("failed to publish change for %s", submission_id, exc_info=True)

    @asynccontextmanager
    async def _subscribe(self, submission_id: UUID) -> AsyncIterator[Subscription]:
        pubsub = self._client.pubsub()
        try:
            await pubsub.subscribe(channel_for(submission_id))
            yield _RedisSubscription(pubsub)
        except RedisError:
            logger.warning("could not subscribe to %s; polling only", submission_id, exc_info=True)
            yield _PollingSubscription()
        finally:
            with suppress(RedisError):  # best-effort cleanup
                await pubsub.aclose()

    def subscribe(self, submission_id: UUID) -> AbstractAsyncContextManager[Subscription]:
        return self._subscribe(submission_id)

    async def close(self) -> None:
        await self._client.aclose()


class _PollingSubscription(Subscription):
    """No push channel: just wait out the caller's poll interval."""

    async def wait(self, timeout_seconds: float) -> bool:
        await asyncio.sleep(timeout_seconds)
        return False


class InMemoryEventBus(ExecutionEventBus):
    """No Redis. The stream degrades to polling PostgreSQL.

    Used by the test suite and as the fallback when Redis is not configured.
    """

    def __init__(self) -> None:
        self.published: list[UUID] = []

    async def publish(self, submission_id: UUID) -> None:
        self.published.append(submission_id)

    @asynccontextmanager
    async def _subscribe(self, submission_id: UUID) -> AsyncIterator[Subscription]:
        yield _PollingSubscription()

    def subscribe(self, submission_id: UUID) -> AbstractAsyncContextManager[Subscription]:
        return self._subscribe(submission_id)
