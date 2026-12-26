from devopspilot.clients.github_client import GitHubClient
from devopspilot.config import load_github_config
from devopspilot.exceptions import GitHubAPIError


def main() -> None:
    try:
        config = load_github_config()

        print("Configuration loaded successfully.")
        print(f"Repository: {config.owner}/{config.repo}")

        with GitHubClient(config) as client:
            user = client.get_authenticated_user()
            repository = client.get_repository()

            print("\nGitHub authentication successful!")
            print(f"Authenticated user: {user['login']}")

            print("\nRepository information:")
            print(f"Name: {repository['name']}")
            print(f"Full name: {repository['full_name']}")
            print(f"Private: {repository['private']}")
            print(f"Default branch: {repository['default_branch']}")
            print(f"URL: {repository['html_url']}")

        print("\nGitHub client test completed successfully.")

    except ValueError as error:
        print(f"Configuration error: {error}")
        raise SystemExit(1) from None

    except GitHubAPIError as error:
        print(f"GitHub error: {error}")
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
