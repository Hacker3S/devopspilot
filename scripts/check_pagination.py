from typing import Any

import httpx

from devopspilot.clients.github_client import GitHubClient
from devopspilot.config import GitHubConfig
from devopspilot.exceptions import (
    GitHubAPIError,
    GitHubRateLimitError,
    InputValidationError,
)
from devopspilot.services.github_service import (
    summarize_workflow_jobs,
)

CONFIG = GitHubConfig(
    token="dummy-test-token",
    owner="test-owner",
    repo="test-repo",
)


def make_job(
    job_id: int,
    conclusion: str = "success",
) -> dict[str, Any]:
    return {
        "id": job_id,
        "name": f"Job {job_id}",
        "status": "completed",
        "conclusion": conclusion,
        "steps": [],
    }


def fetch_pages(
    pages: list[dict[str, Any]],
    *,
    page_size: int = 100,
    max_pages: int = 10,
) -> tuple[dict[str, Any], list[int]]:
    calls: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "api.github.com"
        assert request.url.scheme == "https"
        assert request.method == "GET"
        assert request.url.params["filter"] == "latest"
        assert int(request.url.params["per_page"]) == page_size

        page = int(request.url.params["page"])
        calls.append(page)

        assert 1 <= page <= len(pages)

        return httpx.Response(
            200,
            json=pages[page - 1],
            headers={
                "Link": ('<https://untrusted.example/next>; rel="next"'),
            },
        )

    with GitHubClient(
        CONFIG,
        transport=httpx.MockTransport(handler),
    ) as client:
        result = client.list_workflow_jobs(
            run_id=123,
            limit=page_size,
            max_pages=max_pages,
        )

    return result, calls


def main() -> None:
    jobs = [
        make_job(
            job_id,
            "failure" if job_id == 215 else "success",
        )
        for job_id in range(1, 251)
    ]

    pages = [
        {"total_count": 250, "jobs": jobs[:100]},
        {"total_count": 250, "jobs": jobs[100:200]},
        {"total_count": 250, "jobs": jobs[200:]},
    ]

    result, calls = fetch_pages(pages)

    assert calls == [1, 2, 3]
    assert len(result["jobs"]) == 250
    assert result["pagination"]["data_complete"] is True

    print("[PASS] Multi-page collection retrieval")

    analysis = summarize_workflow_jobs(result)

    assert analysis["failed_jobs"] == 1
    assert analysis["successful_jobs"] == 249
    assert analysis["failed_job_details"][0]["id"] == 215
    assert analysis["all_jobs_successful"] is False

    print("[PASS] Failure detected on later page")

    print("[PASS] Untrusted pagination URLs ignored")

    result, calls = fetch_pages(
        pages,
        max_pages=2,
    )

    assert calls == [1, 2]
    assert len(result["jobs"]) == 200
    assert result["pagination"]["limit_reached"] is True

    print("[PASS] Maximum page limit enforced")

    analysis = summarize_workflow_jobs(result)

    assert analysis["data_complete"] is False
    assert analysis["success_rate"] == 100
    assert analysis["all_jobs_successful"] is False

    print("[PASS] Incomplete data prevents false readiness")

    duplicate_pages = [
        {
            "total_count": 4,
            "jobs": [make_job(1), make_job(2)],
        },
        {
            "total_count": 4,
            "jobs": [make_job(2), make_job(3)],
        },
        {
            "total_count": 4,
            "jobs": [make_job(4)],
        },
    ]

    result, calls = fetch_pages(
        duplicate_pages,
        page_size=2,
    )

    assert len(result["jobs"]) == 4
    assert result["pagination"]["duplicate_count"] == 1
    assert result["pagination"]["data_complete"] is False
    assert summarize_workflow_jobs(result)["all_jobs_successful"] is False

    print("[PASS] Duplicate records detected and removed")

    inconsistent_pages = [
        {
            "total_count": 4,
            "jobs": [make_job(1), make_job(2)],
        },
        {
            "total_count": 3,
            "jobs": [make_job(3), make_job(4)],
        },
    ]

    result, calls = fetch_pages(
        inconsistent_pages,
        page_size=2,
    )

    assert result["pagination"]["consistent"] is False
    assert result["pagination"]["data_complete"] is False

    print("[PASS] Changing collection totals detected")

    result, calls = fetch_pages(
        [
            {"total_count": 0, "jobs": []},
        ]
    )

    assert calls == [1]
    assert result["pagination"]["data_complete"] is True
    assert summarize_workflow_jobs(result)["all_jobs_successful"] is False

    print("[PASS] Empty collection handled safely")

    result, calls = fetch_pages(
        [
            {"total_count": 2, "jobs": [make_job(1)]},
        ]
    )

    assert result["pagination"]["data_complete"] is False

    print("[PASS] Unexpected short page detected")

    invalid_pages = [
        [{"total_count": 1, "jobs": "invalid"}],
        [{"total_count": 1, "jobs": [{}]}],
        [{"total_count": -1, "jobs": []}],
        [{"total_count": True, "jobs": []}],
    ]

    for invalid in invalid_pages:
        try:
            fetch_pages(invalid)

        except GitHubAPIError:
            pass

        else:
            raise AssertionError("Malformed pagination response accepted.")

    print("[PASS] Malformed API responses rejected")

    try:
        fetch_pages(pages, page_size=101)

    except InputValidationError:
        pass

    else:
        raise AssertionError("Invalid page size accepted.")

    print("[PASS] Invalid pagination parameters rejected")

    result, calls = fetch_pages(
        [
            {
                "total_count": 2,
                "jobs": [make_job(1), make_job(2)],
            },
        ]
    )

    analysis = summarize_workflow_jobs(result)

    assert analysis["data_complete"] is True
    assert analysis["all_jobs_successful"] is True

    print("[PASS] Complete successful pipeline recognized")

    rate_limit_calls: list[int] = []

    def rate_limit_handler(
        request: httpx.Request,
    ) -> httpx.Response:
        page = int(request.url.params["page"])
        rate_limit_calls.append(page)

        if page == 1:
            return httpx.Response(
                200,
                json={
                    "total_count": 3,
                    "jobs": [make_job(1), make_job(2)],
                },
            )

        return httpx.Response(
            429,
            headers={"Retry-After": "30"},
            json={"message": "Too many requests"},
        )

    with GitHubClient(
        CONFIG,
        transport=httpx.MockTransport(rate_limit_handler),
    ) as client:
        try:
            client.list_workflow_jobs(
                run_id=123,
                limit=2,
            )

        except GitHubRateLimitError as error:
            assert error.retry_after_seconds == 30
            assert rate_limit_calls == [1, 2]

        else:
            raise AssertionError("Expected rate-limit error during pagination.")

    print("[PASS] Pagination stops on rate-limit errors")

    print("\nAll secure pagination checks passed.")


if __name__ == "__main__":
    main()
