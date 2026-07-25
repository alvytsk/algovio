from httpx import AsyncClient

from app.modules.problems.models import Problem


async def test_health_reports_ok_when_the_database_is_reachable(client: AsyncClient) -> None:
    response = await client.get("/api/v1/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["database"] == "ok"
    assert body["service"] == "algovio-api"
    # Zero, not absent: an operator watching this number needs it to exist
    # before anything has gone wrong.
    assert body["outboxPending"] == 0


async def test_health_counts_undelivered_outbox_events(
    client: AsyncClient, seeded_problem: Problem
) -> None:
    """A climbing count is how you notice the relay has stopped."""
    solution = "class Solution:\n    def two_sum(self, nums, target):\n        return [0, 1]\n"
    await client.post("/api/v1/problems/two-sum/run", json={"sourceCode": solution})

    body = (await client.get("/api/v1/health")).json()

    assert body["status"] == "ok"
    assert body["outboxPending"] == 1
