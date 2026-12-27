import json

from devopspilot.clients.github_client import GitHubClient
from devopspilot.config import load_github_config
from devopspilot.models.rate_limit import RateLimitInfo


def main() -> None:
    headers = {
        "X-RateLimit-Limit": "5000",
        "X-RateLimit-Remaining": "4900",
        "X-RateLimit-Used": "100",
        "X-RateLimit-Reset": "1800000000",
        "X-RateLimit-Resource": "core",
        "Retry-After": "60",
    }

    info = RateLimitInfo.from_headers(headers)

    assert info.limit == 5000
    assert info.remaining == 4900
    assert info.used == 100
    assert info.resource == "core"
    assert info.retry_after == 60
    assert info.reset_at is not None
    assert info.exhausted is False

    print("[PASS] Valid rate-limit headers")

    exhausted = RateLimitInfo.from_headers({"X-RateLimit-Remaining": "0"})

    assert exhausted.exhausted is True

    print("[PASS] Exhausted quota detection")

    missing = RateLimitInfo.from_headers({})

    assert missing.limit is None
    assert missing.remaining is None
    assert missing.reset_at is None
    assert missing.exhausted is False

    print("[PASS] Missing headers")

    invalid = RateLimitInfo.from_headers(
        {
            "X-RateLimit-Limit": "invalid",
            "X-RateLimit-Remaining": "-10",
            "Retry-After": "unknown",
        }
    )

    assert invalid.limit is None
    assert invalid.remaining is None
    assert invalid.retry_after is None

    print("[PASS] Malformed headers")

    invalid_reset = RateLimitInfo.from_headers(
        {"X-RateLimit-Reset": "99999999999999999999"}
    )

    assert invalid_reset.reset_at is None

    print("[PASS] Invalid reset timestamp")

    lowercase = RateLimitInfo.from_headers({"x-ratelimit-remaining": "42"})

    assert lowercase.remaining == 42

    print("[PASS] Case-insensitive headers")

    print("\nChecking live GitHub API...")

    config = load_github_config()

    with GitHubClient(config) as client:
        client.get_repository()

        print(
            json.dumps(
                client.rate_limit.to_dict(),
                indent=2,
            )
        )

        assert client.rate_limit.limit is not None
        assert client.rate_limit.remaining is not None

    print("[PASS] Live rate-limit metadata")

    print("\nAll rate-limit checks passed.")


if __name__ == "__main__":
    main()
