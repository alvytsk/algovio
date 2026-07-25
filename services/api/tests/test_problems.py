from httpx import AsyncClient

from app.modules.problems.models import Problem


async def test_problem_list_is_empty_without_content(client: AsyncClient) -> None:
    response = await client.get("/api/v1/problems")

    assert response.status_code == 200
    assert response.json() == []


async def test_problem_list_returns_the_seeded_problem(
    client: AsyncClient, seeded_problem: Problem
) -> None:
    response = await client.get("/api/v1/problems")

    assert response.status_code == 200
    problems = response.json()
    assert len(problems) == 1
    summary = problems[0]
    assert summary["slug"] == "two-sum"
    assert summary["title"] == "Two Sum"
    assert summary["difficulty"] == "easy"
    assert summary["status"] == "published"
    assert summary["available"] is True
    assert "array" in summary["topics"]
    assert "hash-map-lookup" in summary["patterns"]


async def test_problem_detail_carries_everything_the_workspace_needs(
    client: AsyncClient, seeded_problem: Problem
) -> None:
    response = await client.get("/api/v1/problems/two-sum")

    assert response.status_code == 200
    detail = response.json()
    assert detail["signature"].startswith("def two_sum(")
    assert "class Solution" in detail["starterCode"]
    assert detail["statement"].strip()
    assert detail["publicTestCount"] == 3
    assert detail["languages"] == ["python"]
    assert len(detail["examples"]) == 3
    assert detail["constraints"]


async def test_problem_detail_never_exposes_test_data(
    client: AsyncClient, seeded_problem: Problem
) -> None:
    """Hidden tests must not be reachable through the REST API."""
    response = await client.get("/api/v1/problems/two-sum")

    body = response.text
    assert "tests.hidden" not in body
    assert "testBundleRef" not in body
    assert "hidden-perf-tail" not in body


async def test_unknown_problem_returns_a_structured_404(client: AsyncClient) -> None:
    response = await client.get("/api/v1/problems/does-not-exist")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"
