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
    assert detail["statement"].strip()
    assert detail["publicTestCount"] == 3
    assert sorted(detail["languages"]) == ["python", "typescript"]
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


async def test_detail_returns_one_solution_per_language(
    client: AsyncClient, seeded_problem: Problem
) -> None:
    body = (await client.get("/api/v1/problems/two-sum")).json()

    languages = {solution["language"] for solution in body["solutions"]}
    assert languages == {"python", "typescript"}
    assert sorted(body["languages"]) == ["python", "typescript"]


async def test_detail_no_longer_carries_a_flat_starter(
    client: AsyncClient, seeded_problem: Problem
) -> None:
    body = (await client.get("/api/v1/problems/two-sum")).json()

    assert "starterCode" not in body
    assert "signature" not in body


async def test_each_solution_carries_its_own_signature(
    client: AsyncClient, seeded_problem: Problem
) -> None:
    body = (await client.get("/api/v1/problems/two-sum")).json()

    by_language = {s["language"]: s for s in body["solutions"]}
    assert by_language["python"]["signature"].startswith("def two_sum")
    assert by_language["typescript"]["signature"].startswith("twoSum")
    assert "function twoSum" in by_language["typescript"]["starterCode"]


async def test_list_filters_by_language(client: AsyncClient, seeded_problem: Problem) -> None:
    assert len((await client.get("/api/v1/problems?language=typescript")).json()) == 1
    assert len((await client.get("/api/v1/problems?language=python")).json()) == 1


async def test_list_filters_out_a_problem_that_does_not_offer_the_language(
    client: AsyncClient, seeded_python_only_problem: Problem
) -> None:
    assert (await client.get("/api/v1/problems?language=typescript")).json() == []
    assert len((await client.get("/api/v1/problems?language=python")).json()) == 1


async def test_list_rejects_an_unknown_language(client: AsyncClient) -> None:
    assert (await client.get("/api/v1/problems?language=cobol")).status_code == 422
