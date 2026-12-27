import httpx

from devopspilot.clients.github_client import GitHubClient
from devopspilot.config import GitHubConfig
from devopspilot.exceptions import GitHubAPIError


def main() -> None:
    config = GitHubConfig(
        token="dummy-test-token",
        owner="test-owner",
        repo="test-repo",
    )

    requests = []

    def mock_handler(
        request: httpx.Request,
    ) -> httpx.Response:
        requests.append(request)

        assert request.url.host == "api.github.com"
        assert request.url.scheme == "https"
        assert request.method == "GET"

        assert request.headers["Authorization"] == "Bearer dummy-test-token"

        return httpx.Response(
            200,
            json={"message": "Mock request successful"},
        )

    transport = httpx.MockTransport(mock_handler)

    valid_endpoints = [
        "/user",
        "/repos/test-owner/test-repo",
        "/repos/test-owner/test-repo/actions/workflows",
        "/repos/test-owner/test-repo/actions/runs",
        "/repos/test-owner/test-repo/actions/runs/123",
        "/repos/test-owner/test-repo/actions/runs/123/jobs",
        "/repos/test-owner/test-repo/actions/jobs/456",
    ]

    invalid_endpoints = [
        "https://example.com/collect",
        "//example.com/collect",
        "http://api.github.com/user",
        "/repos/test-owner/../secret",
        "/repos/test-owner/..",
        "/repos/test-owner/%2e%2e",
        "/user?redirect=example.com",
        "/user#fragment",
        "/repos/test-owner/test-repo/actions/secrets",
        "/repos/test-owner/test-repo/actions/runs/-1",
    ]

    with GitHubClient(
        config,
        transport=transport,
    ) as client:
        for endpoint in valid_endpoints:
            result = client._get(endpoint)

            assert result["message"] == ("Mock request successful")

            print(f"[PASS] Allowed: {endpoint}")

        request_count = len(requests)

        for endpoint in invalid_endpoints:
            try:
                client._get(endpoint)

            except ValueError:
                print(f"[PASS] Blocked: {endpoint}")

            else:
                raise AssertionError(f"Unsafe endpoint accepted: {endpoint}")

        assert len(requests) == request_count

        print("[PASS] Invalid endpoints made no HTTP requests")

    redirect_requests = []

    def redirect_handler(
        request: httpx.Request,
    ) -> httpx.Response:
        redirect_requests.append(request)

        return httpx.Response(
            302,
            headers={"Location": "https://example.com/collect"},
        )

    with GitHubClient(
        config,
        transport=httpx.MockTransport(redirect_handler),
    ) as client:
        try:
            client._get("/user")

        except GitHubAPIError as error:
            assert str(error) == ("Unexpected redirect from GitHub API.")

            print("[PASS] Redirect rejected")

        else:
            raise AssertionError("Redirect was accepted")

    assert len(redirect_requests) == 1

    print("[PASS] Redirect destination was not contacted")

    print("\nAll API client security checks passed.")


if __name__ == "__main__":
    main()
