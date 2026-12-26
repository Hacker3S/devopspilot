import os

import httpx
from dotenv import load_dotenv

load_dotenv()


def main() -> None:
    token = os.getenv("GITHUB_TOKEN")

    if not token:
        print("Error: GITHUB_TOKEN is not configured.")
        return

    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
    }

    try:
        response = httpx.get(
            "https://api.github.com/user",
            headers=headers,
            timeout=10.0,
        )

        response.raise_for_status()

        user = response.json()

        print("GitHub authentication successful!")
        print(f"Authenticated user: {user['login']}")
        print(f"HTTP status: {response.status_code}")

    except httpx.HTTPStatusError as error:
        print(
            "GitHub API error:",
            error.response.status_code,
        )

    except httpx.RequestError:
        print("Unable to connect to GitHub.")


if __name__ == "__main__":
    main()
