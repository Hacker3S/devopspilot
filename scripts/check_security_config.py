from devopspilot.config import (
    GitHubConfig,
    load_github_config,
)


def main() -> None:
    config = load_github_config()

    print("Checking actual configuration...")
    print(config)

    assert config.token not in repr(config)
    print("[PASS] Token hidden from representation")

    valid_config = {
        "token": "dummy-test-token",
        "owner": "test-owner",
        "repo": "test-repo",
    }

    test_cases = [
        ("Missing token", {"token": ""}),
        ("Token whitespace", {"token": "invalid token"}),
        ("Invalid owner", {"owner": "../admin"}),
        ("Invalid repository", {"repo": "../secret"}),
        ("Invalid repository path", {"repo": ".."}),
        ("Untrusted API URL", {"base_url": "https://example.com"}),
        ("Invalid timeout", {"timeout": -1}),
        ("Excessive timeout", {"timeout": 100}),
        ("Non-finite timeout", {"timeout": float("nan")}),
    ]

    failures = 0

    for name, changes in test_cases:
        try:
            GitHubConfig(**{**valid_config, **changes})

        except ValueError:
            print(f"[PASS] {name}")

        else:
            print(f"[FAIL] {name}")
            failures += 1

    if failures:
        raise SystemExit(1)

    print("\nAll security configuration checks passed.")


if __name__ == "__main__":
    main()
